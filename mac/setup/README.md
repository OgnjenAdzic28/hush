# Hush Setup for macOS

This is a development build. Public distribution still needs Developer ID signing and Apple notarization. Keep the app off the release until it passes both Apple checks.

The app installs a private MCP executable under `~/Library/Application Support/Hush/bin`. Editor links use that exact path. Setup leaves the shell, CLI installation, skills and existing agent settings alone. Voice is optional and uses the standard Voice installer, including its check for an existing app.

To build and test with the two v0.7.0 Mac release archives in the same directory, run from the repository root on a Mac with Xcode installed.

```sh
mac/setup/build "$PWD" "$PWD/target/Hush Setup.app"
mac/setup/test "$PWD/target/Hush Setup.app"
mac/setup/test "$PWD/target/Hush Setup.app" --voice
```

Use an unused output path. The tests run in temporary home directories. The Voice test downloads a runtime and model. Neither test opens the interface, connects an editor or asks for desktop permissions.

Before distribution, sign the app with Developer ID Application and the hardened runtime, notarize it and staple the ticket. Check the signed app with `syspolicy_check distribution` and `spctl --assess --type execute`. Test the downloaded copy on a clean Mac.
