# Mac distribution

Use the universal CLI archive from the tagged release. The bundle contains the same executable, the app icon, the license and a manifest. It starts `hush mcp` over stdio without running `hush setup`.

1. Update the version and published archive hashes in `Formula/hush.rb`. Update both JSON files and the release URL here.
2. Run `python3 distribution/bundle.py hush-macos.tar.gz hush-macos.mcpb`. For a new version, check the printed hash against an independent build from the same release before recording it in `server.json`. The script fails until the hashes match.
3. Validate the manifest with the MCPB CLI, unpack the bundle, then run `scripts/quiet python3 distribution/smoke.py <unpacked-directory> <brew-hush-binary>` on a Mac. This lists tools without calling them.
4. After release approval, add the bundle and its checksum to the matching GitHub release. Copy the reviewed formula to the Homebrew tap. Test a fresh install and compare both downloads to the reviewed files.
5. Run **Mac distribution** on main with publishing selected only after approval. The workflow checks the public bundle before it requests a registry listing. Verify the published version and hash on the registry.
