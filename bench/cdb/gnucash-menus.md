# GnuCash menus after reconciliation

I use this check for [#350](https://github.com/OgnjenAdzic28/hush/issues/350) because a payment task can pass using a toolbar button or Cmd+S while the menu bar still belongs to the closed window.

Use a disposable copy of a book with transactions. Keep GnuCash on the lane and another app in front. Use only the disposable process and its window titles. Do not run this against an existing session or a real book.

1. Open a register. Check that its outline includes File and Actions. Use the Actions menu to open Reconcile.
2. Accept the statement details. Wait for the reconciliation window to replace the details dialog. Check that its menus include Reconcile.
3. Cancel and confirm. Once the window disappears, immediately run `menu File > Properties` on the original register. Check that Book Options opens, then close it.
4. Reopen Reconcile. Balance the disposable statement, choose Finish and repeat the Properties check. Verify the register has a pending change, then run `menu File > Save` and read the window title again. The unsaved marker should disappear.
5. Discard the temporary book. Record any activation during the menu steps separately from startup.

If the menu lists only the app name or still lists Reconcile, capture the available menu titles and the target window title before doing anything else. Switching apps can mask the failure.

On macOS 27.2 with GnuCash 5 I saw Book Options open on both paths and the unsaved marker disappear after Save. This was a manual background check with the CDB-G03 disposable book and menu diagnostics. It does not establish that GTK always restores menus.
