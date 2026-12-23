//! Short-lived routing data shared between the host and one-shot commands.
//! A route is useful only for its original process lifetime and window.
use std::fs::{File, TryLockError};
use std::hash::{DefaultHasher, Hash, Hasher};
use std::io::{Read, Seek, Write};
use std::os::unix::fs::{MetadataExt, OpenOptionsExt};
use std::path::{Path, PathBuf};
use std::time::{Duration, SystemTime, UNIX_EPOCH};

const NAME: &str = "hush-hover-v1";
const MAX: usize = 64;
// pid, start time in microseconds, window, structural region
type Entry = (i32, u64, u32, u64);

// The daemon and CLI may have different TMPDIRs. Never use an environment
// variable or follow a symlink to select either the store or the launch lock.
fn open(name: &str, create: bool) -> Option<File> {
    let mut buf = [0u8; libc::PATH_MAX as usize];
    // SAFETY: the output buffer is writable for exactly the supplied size.
    let len = unsafe {
        libc::confstr(
            libc::_CS_DARWIN_USER_TEMP_DIR,
            buf.as_mut_ptr().cast(),
            buf.len(),
        )
    };
    let dir = std::ffi::CStr::from_bytes_with_nul(buf.get(..len)?).ok()?;
    let path = Path::new(dir.to_str().ok()?);
    // Darwin spells /private/var as /var. Resolve that single system alias
    // explicitly so the kernel can reject symlinks in every path component.
    let root = PathBuf::from("/private/var/folders");
    let dir = root.join(
        path.strip_prefix(&root)
            .or_else(|_| path.strip_prefix("/var/folders"))
            .ok()?,
    );
    let owner = dir.symlink_metadata().ok()?;
    // SAFETY: geteuid takes no parameters.
    let uid = unsafe { libc::geteuid() };
    if !owner.is_dir() || owner.uid() != uid || owner.mode() & 0o077 != 0 {
        return None;
    }
    let file = File::options()
        .read(true)
        .write(true)
        .create(create)
        .truncate(false)
        .mode(0o600)
        .custom_flags(libc::O_NOFOLLOW_ANY | libc::O_NONBLOCK)
        .open(dir.join(name))
        .ok()?;
    let meta = file.metadata().ok()?;
    (meta.is_file() && meta.uid() == uid && meta.mode() & 0o077 == 0 && meta.nlink() == 1)
        .then_some(file)
}

// A background request can briefly contend with another client writing
// the same file. Never wait indefinitely or stall the workspace observer.
const STORE_WAIT: Duration = Duration::from_millis(100);

fn lock(limit: Duration, attempt: impl Fn() -> Result<(), TryLockError>) -> Option<()> {
    let mut acquired = None;
    crate::lane::wait(limit, || match attempt() {
        Ok(()) => {
            acquired = Some(());
            true
        }
        Err(TryLockError::WouldBlock) => false,
        Err(TryLockError::Error(_)) => true,
    });
    acquired
}

pub(super) fn launch_lock(limit: Duration) -> Option<File> {
    let file = open("hush-hover-launch.lock", true)?;
    lock(limit, || file.try_lock())?;
    Some(file)
}

fn started(pid: i32) -> Option<u64> {
    if pid <= 0 {
        return None;
    }
    let mut info = std::mem::MaybeUninit::<libc::proc_bsdinfo>::uninit();
    let size = size_of::<libc::proc_bsdinfo>() as i32;
    // SAFETY: the buffer has the size and alignment requested by PROC_PIDTBSDINFO.
    let n = unsafe {
        libc::proc_pidinfo(
            pid,
            libc::PROC_PIDTBSDINFO,
            0,
            info.as_mut_ptr().cast(),
            size,
        )
    };
    if n != size {
        return None;
    }
    // SAFETY: proc_pidinfo filled the complete structure.
    let info = unsafe { info.assume_init() };
    // SAFETY: geteuid takes no parameters.
    if info.pbi_pid != pid as u32 || info.pbi_uid != unsafe { libc::geteuid() } {
        return None;
    }
    info.pbi_start_tvsec
        .checked_mul(1_000_000)?
        .checked_add(info.pbi_start_tvusec)
}

// Detect torn writes and accidental changes to otherwise valid numbers.
// The user-private directory and file permissions are the trust boundary.
fn checksum(routes: &[Entry]) -> u64 {
    let mut h = DefaultHasher::new();
    routes.hash(&mut h);
    h.finish()
}

fn decode(bytes: &[u8]) -> Option<Vec<Entry>> {
    let (routes, sum): (Vec<Entry>, u64) = serde_json::from_slice(bytes).ok()?;
    (routes.len() <= MAX && checksum(&routes) == sum).then_some(routes)
}

fn read(file: &mut File) -> Option<Vec<Entry>> {
    let mut bytes = Vec::new();
    file.take(8193).read_to_end(&mut bytes).ok()?;
    if bytes.len() > 8192 {
        return None;
    }
    decode(&bytes)
}

fn update(pid: i32, entry: Option<Entry>) -> Option<()> {
    let mut file = open(NAME, entry.is_some())?;
    let limit = if entry.is_some() {
        STORE_WAIT
    } else {
        Duration::ZERO
    };
    lock(limit, || file.try_lock())?;
    let mut routes = read(&mut file).unwrap_or_default();
    let previous = routes.len();
    routes.retain(|&(p, ..)| p != pid);
    if let Some(route) = entry {
        if routes.len() == MAX {
            routes.remove(0);
        }
        routes.push(route);
    } else if previous == routes.len() {
        return Some(());
    }
    let bytes = serde_json::to_vec(&(&routes, checksum(&routes))).ok()?;
    file.rewind().ok()?;
    file.set_len(0).ok()?;
    file.write_all(&bytes).ok()
}

pub(super) fn remember(pid: i32, window: u32, region: u64, sampled: SystemTime) {
    if let Some(start) = started(pid)
        && let Ok(before) = sampled.duration_since(UNIX_EPOCH)
        && u128::from(start) >= before.as_micros()
    {
        let _ = update(pid, Some((pid, start, window, region)));
    }
}

pub(super) fn forget(pid: i32) {
    let _ = update(pid, None);
}

fn lookup(routes: &[Entry], pid: i32, start: u64, window: u32) -> Option<u64> {
    let mut matching = routes.iter().filter(|&&(p, ..)| pid == p);
    let &(_, time, id, tag) = matching.next()?;
    (matching.next().is_none()
        && start == time
        && window == id
        && id != 0
        && tag > 0
        && tag <= i64::MAX as u64)
        .then_some(tag)
}

pub(super) fn region(pid: i32, window: u32) -> Option<u64> {
    let mut file = open(NAME, false)?;
    lock(STORE_WAIT, || file.try_lock_shared())?;
    lookup(&read(&mut file)?, pid, started(pid)?, window)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn retries_contention_only_when_the_caller_can_wait() {
        let first = std::cell::Cell::new(true);
        let attempt = || {
            if first.replace(false) {
                Err(TryLockError::WouldBlock)
            } else {
                Ok(())
            }
        };
        assert_eq!(lock(Duration::ZERO, attempt), None);
        first.set(true);
        assert_eq!(lock(STORE_WAIT, attempt), Some(()));
    }

    #[test]
    fn exact_lifetime_and_window_only() {
        let route = (24, 700, 410, 5601);
        assert_eq!(lookup(&[route], 24, 700, 410), Some(5601));
        assert_eq!(lookup(&[route], 24, 701, 410), None);
        assert_eq!(lookup(&[route], 23, 700, 410), None);
        assert_eq!(lookup(&[route], 24, 700, 411), None);
        assert_eq!(lookup(&[route, route], 24, 700, 410), None);
    }

    #[test]
    fn damaged_or_oversized_records_are_not_routes() {
        let mut routes = vec![(24, 700, 410, 5601)];
        let sum = checksum(&routes);
        let encode = |routes: &[Entry], sum| serde_json::to_vec(&(routes, sum)).unwrap();
        let bytes = encode(&routes, sum);
        assert_eq!(decode(&bytes), Some(routes.clone()));
        assert_eq!(decode(&bytes[..bytes.len() - 1]), None);
        routes[0].3 += 1;
        assert_eq!(decode(&encode(&routes, sum)), None);
        routes.resize(MAX + 1, (42, 900, 500, 302));
        assert_eq!(decode(&encode(&routes, checksum(&routes))), None);
    }
}
