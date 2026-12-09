# Auto Upload for Windows

[Download the Windows installer](https://github.com/whoisyouridol/auto-upload-extension-releases/releases/latest/download/auto-upload-setup.zip)

This repository distributes the Auto Upload Chrome extension and its Windows installer. You can download and update without Git, Node.js, or a GitHub account. The application source is maintained in the project repository.

## Install for the first time

1. Download `auto-upload-setup.zip` and extract the entire archive into its own folder.
2. Double-click `Install.cmd` and wait for the download to finish.
3. In Chrome, open `chrome://extensions`, turn on **Developer mode**, and click **Load unpacked**. Select the `extension` folder shown by the installer. The installer copies its path to the clipboard.
4. Pin Auto Upload to the Chrome toolbar.

For new installations starting with setup version 0.7.20, `extension` appears alongside the extracted setup folder, one level above `Install.cmd`. Keep both folders in place. You can delete the downloaded ZIP after installation. Existing installations keep their current extension folder.

## Update

If you used an older installer with a desktop update shortcut, run the latest `Install.cmd` once. If Chrome already uses the installed extension folder, click **Reload** on the Auto Upload card.

1. Finish the current listing transfer.
2. Go to `chrome://extensions`, turn on **Developer mode**, and click **Update** at the top.
3. Refresh open Myhome, SS.ge, or CRM tabs if needed.

Auto Upload checks for a new package when Chrome starts and about every two minutes. It prepares the package in the background and applies it after you click **Update**.

## Release files

- `auto-upload-extension.zip` contains the Chrome extension files.
- `extension-update.json` contains the version, download URL, size, and SHA-256 checksum.
- `auto-upload-setup.zip` contains the Windows installer, local update helper, and setup instructions.

Auto Upload connects to the local CRM, API, and photo storage configured by the application owner. [Browse all releases](https://github.com/whoisyouridol/auto-upload-extension-releases/releases)

## Publish a version

1. In the private source repository, push a version tag such as `extension-v0.7.20` and wait for **Extension packages** to pass.
2. Open **Publish extension release**, choose `main`, and enter the version. Leave **Verify the build and files without publishing** selected to check the package first. [Open the publishing workflow](https://github.com/whoisyouridol/auto-upload/actions/workflows/publish-extension.yml)
3. To make the verified release **Latest**, run the workflow again with that option cleared. Verify the permanent installer link after the run. Re-running the workflow for the same published version checks its files.

The workflow runs as the repository owner, `whoisyouridol`. The private repository stores `RELEASE_PUBLISH_TOKEN`. Use a fine-grained token scoped to `whoisyouridol/auto-upload-extension-releases` with **Contents → Read and write**.
