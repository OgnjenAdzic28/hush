//! Percentiles over measured samples.

/// The value below which `p` (0 to 100) percent of `values` fall, by the
/// nearest-rank method; `None` with no values.
pub(crate) fn percentile(values: &[f64], p: f64) -> Option<f64> {
    if values.is_empty() {
        return None;
    }
    let mut sorted = values.to_vec();
    sorted.sort_by(f64::total_cmp);
    let rank = ((p / 100.0) * sorted.len() as f64).ceil() as usize;
    Some(sorted[rank.clamp(1, sorted.len()) - 1])
}

/// p50, p95 and p99 of `values`, rounded to 0.1.
pub(crate) fn spread(values: &[f64]) -> serde_json::Value {
    let round = |v: Option<f64>| v.map(|v| (v * 10.0).round() / 10.0);
    serde_json::json!({
        "n": values.len(),
        "p50": round(percentile(values, 50.0)),
        "p95": round(percentile(values, 95.0)),
        "p99": round(percentile(values, 99.0)),
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn nearest_rank_percentiles() {
        let values: Vec<f64> = (1..=100).map(f64::from).collect();
        assert_eq!(percentile(&values, 50.0), Some(50.0));
        assert_eq!(percentile(&values, 99.0), Some(99.0));
        assert_eq!(percentile(&[3.0], 95.0), Some(3.0));
        assert_eq!(percentile(&[], 50.0), None);
    }
}
