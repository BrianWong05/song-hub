# Car USB export constraints for macOS and Windows

**Status:** Decision record  
**Question:** What filesystem, mounted-volume discovery, filename, folder, copy-verification, and safe-removal constraints must Song Hub respect when exporting an MP3 and its paired LRC file to a typical car USB drive?

## Decision

Song Hub should treat USB export as a conservative, verified copy operation—not as a disk-management or formatting feature.

For the MVP:

1. Offer mounted **FAT32** volumes as the broadly compatible choice.
2. Offer mounted **exFAT** volumes with a visible “check your car manual” warning.
3. Do not offer NTFS, APFS, HFS+, network volumes, optical media, read-only volumes, internal disks, or an uncertain path as export targets.
4. Never format, repartition, repair, or erase a drive.
5. Export each track as a same-stem pair in one artist folder:

   ```text
   <USB root>/<Artist>/<Artist> - <Title> [<Version>].mp3
   <USB root>/<Artist>/<Artist> - <Title> [<Version>].lrc
   ```

6. Never silently overwrite. Treat the MP3 and LRC as one logical pair, copy through temporary files, verify both, then publish both final names.
7. Report **Export verified** separately from **Safe to unplug**. The latter is shown only after the operating system confirms an eject/unmount request.

This policy is intentionally more restrictive than either desktop operating system. A filesystem that macOS or Windows can write is not necessarily one a car can read.

## Why FAT32 is the default and exFAT is conditional

The car manuals show meaningful model and generation differences:

- A 2022 Toyota Camry manual specifies FAT16/32, up to 3,000 folders, 9,999 files, 255 files per folder, and at most eight folder levels; it recommends no more than two levels. It lists MP3 among the playable formats and supports 32–320 kbps MPEG-1 Layer III audio. [Toyota, “Operating information”](https://www.toyota.com/owners/warranty-owners-manuals/digital/article/camry-hv/2022/om06248u/ch04se060401/)
- A Mazda Connect manual recommends USB capacity of 32 GB or less and says that FAT32 is supported while formats such as NTFS are not. [Mazda Connect Owner’s Manual, “USB”](https://www.mazdausa.com/static/manuals/mazdaconnect-6gb/contents/48020700.html)
- A Kia infotainment manual recommends FAT16/32 but also accepts exFAT and NTFS; the same manual allows 20 directory layers, 2,000 folders, 8,000 files, and 255-byte folder/file names. [Kia User’s Manual, “Product specifications”](https://ownersmanual.kia.com/ivi/STD_GEN5W/AVNT/USA/English/012_Appendix_4.html)

These are representative constraints, not a universal vehicle standard. They support three conclusions:

- **FAT32 is the safest unknown-car default.**
- **exFAT is useful but cannot be assumed.** It should be accepted only with a warning unless the user has confirmed the car manual.
- **Shallow folders and modest names beat desktop filesystem maxima.** One artist directory is comfortably inside the representative limits.

Apple describes MS-DOS (FAT) and exFAT as Windows-compatible formats and recommends FAT for volumes up to 32 GB and exFAT for larger volumes. That is desktop interoperability guidance, not a promise of car compatibility. [Apple, “Format a disk for Windows computers in Disk Utility on Mac”](https://support.apple.com/en-ca/guide/disk-utility/dskutl1010/mac)

FAT32 has a 4 GiB maximum file size, while exFAT supports much larger files. Song Hub should still reject any individual export that exceeds the target filesystem limit, although a normal MP3 or LRC should be far below it. [Microsoft, “File System Functionality Comparison”](https://learn.microsoft.com/en-us/windows/win32/fileio/filesystem-functionality-comparison)

## Mounted-volume discovery

Volume discovery and file operations belong in the local backend, not in the browser UI. The frontend should receive opaque volume identifiers and metadata, then send back only the selected identifier. The backend must resolve the identifier again immediately before copying.

### macOS

Use Foundation’s mounted-volume enumeration with volume resource keys. Apple provides:

- `FileManager.mountedVolumeURLs(...)` for mounted volumes. [Apple, `mountedVolumeURLs`](https://developer.apple.com/documentation/foundation/filemanager/mountedvolumeurls%28includingresourcevaluesforkeys%3Aoptions%3A%29)
- Resource values for whether a volume is local, internal, removable, ejectable, browsable, read-only, and its filesystem type and available capacity. [Apple, `URLResourceKey`](https://developer.apple.com/documentation/foundation/urlresourcekey?language=objc)

An eligible default target is local, browsable, non-internal, writable, and FAT32 or exFAT. “Removable” and “ejectable” are useful signals, but the UI should still require an explicit user choice because removable-media reporting can vary by enclosure and device.

### Windows

Use `GetLogicalDrives` or `GetLogicalDriveStringsW` to enumerate assigned drive roots. Enumeration alone includes local volumes, removable media, and mapped network shares, so it is not a USB test. [Microsoft, `GetLogicalDrives`](https://learn.microsoft.com/en-us/windows/win32/api/fileapi/nf-fileapi-getlogicaldrives)

For each root:

- Use `GetDriveTypeW` to exclude network, optical, and RAM drives. Microsoft notes that `DRIVE_REMOVABLE` can include thumb drives, while some flash devices can report as fixed; it recommends device properties when the caller needs to determine whether a drive is USB-type. [Microsoft, `GetDriveTypeW`](https://learn.microsoft.com/en-us/windows/win32/api/fileapi/nf-fileapi-getdrivetypew)
- Use `GetVolumeInformationW` for filesystem name, volume identifier, maximum component length, Unicode support, and the read-only flag. [Microsoft, `GetVolumeInformationW`](https://learn.microsoft.com/en-us/windows/win32/api/fileapi/nf-fileapi-getvolumeinformationw)
- Use `GetDiskFreeSpaceExW` for space available to the current user. [Microsoft, `GetDiskFreeSpaceExW`](https://learn.microsoft.com/en-us/windows/win32/api/fileapi/nf-fileapi-getdiskfreespaceexw)
- If the implementation needs a positive USB classification, map the volume to its device instance and inspect the Plug and Play removal/device properties; do not infer “USB” from a drive letter alone.

The app should hide fixed system disks by default and provide no arbitrary destination-path textbox. Before every write, canonicalize the resolved destination and confirm it remains beneath the selected mount root. Recheck the volume identity so unplugging one drive and inserting another under the same mount point does not silently redirect an export.

## Filename and folder policy

Windows’ cross-filesystem naming rules exclude `< > : " / \ | ? *`, control characters, reserved device names such as `CON`, `PRN`, `AUX`, `NUL`, `COM1` and `LPT1`, and names ending in a space or period. Windows also advises callers not to assume case sensitivity. [Microsoft, “Naming Files, Paths, and Namespaces”](https://learn.microsoft.com/en-us/windows/win32/fileio/naming-a-file)

The export-name policy should therefore:

- normalize Unicode to NFC;
- replace forbidden characters and control characters with a space or hyphen;
- collapse repeated whitespace;
- trim leading/trailing spaces and periods;
- protect Windows reserved device names even when followed by an extension;
- compare destination names case-insensitively;
- cap the artist directory at **80 UTF-8 bytes**, the shared filename stem at **120 UTF-8 bytes**, and the root-relative path at **240 UTF-8 bytes**;
- preserve the extension and any duplicate suffix while truncating;
- apply exactly the same final stem to `.mp3` and `.lrc`.

FAT32 and exFAT support Unicode long filenames at the filesystem level, and exFAT permits names up to 255 Unicode characters. [Microsoft, “Naming Files, Paths, and Namespaces”](https://learn.microsoft.com/en-us/windows/win32/fileio/naming-a-file) [Microsoft, “exFAT File System Specification,” §7.7](https://learn.microsoft.com/en-us/windows/win32/fileio/exfat-specification#77-file-name-directory-entry)

That does **not** guarantee that a car can render every Traditional Chinese glyph. For example, the cited Kia system documents a particular Simplified Chinese character set rather than arbitrary Unicode. Song Hub should preserve the user’s Traditional Chinese metadata and filenames, but label car-side text rendering and LRC display as device-dependent.

The representative Toyota, Mazda, and Kia manuals enumerate playable audio formats but make no general promise that an `.lrc` companion is displayed. Therefore, same-stem pairing is the correct export convention, but the app must promise only that the LRC was copied—not that the car will show synchronized lyrics.

## Duplicate and overwrite rules

Resolve the whole pair before copying:

1. **Neither final file exists:** use the requested stem.
2. **Both exist and their hashes match the source pair:** report “Already exported” and do not rewrite.
3. **Only one exists and it matches the corresponding source:** copy the missing companion through the normal verified path.
4. **Any existing file differs:** default to the next free shared suffix, such as ` (2)`, applied to both files.
5. **Explicit Replace:** replace both members as a unit. Never replace only the MP3 or only the LRC.

The app must not delete unrelated destination files. If a copy fails, it may remove only temporary files it created for that export.

## Copy and verification contract

FAT32 and exFAT do not provide metadata journaling, so sudden removal can leave partial state even if ordinary writes appeared to succeed. [Microsoft, “File System Functionality Comparison”](https://learn.microsoft.com/en-us/windows/win32/fileio/filesystem-functionality-comparison)

For each pair:

1. Revalidate target identity, filesystem, writability, and available space.
2. Reserve enough free space for both files plus a small safety margin.
3. Copy both sources to unique temporary names in the final artist directory.
4. Close write handles and request an OS-level flush.
5. Re-open each temporary destination, stream it from the target drive, and compare its byte length and SHA-256 hash with the source.
6. Rename the verified temporary files to the two final names.
7. Recheck that both final files exist with the expected sizes and hashes.
8. Record the volume identifier, final relative paths, source hashes, destination hashes, and completion time in the local export history.

On Windows, `FlushFileBuffers` writes buffered information for a file to the device; Microsoft also documents flushing through a volume handle. [Microsoft, `FlushFileBuffers`](https://learn.microsoft.com/en-us/windows/win32/api/fileapi/nf-fileapi-flushfilebuffers)

On macOS, `fsync` moves modified file data and attributes toward permanent storage, while `F_FULLFSYNC`, when the target filesystem supports it, additionally asks the drive to flush its own buffers. Fall back to `fsync` if the stronger operation is unavailable. Apple warns that even a full flush is ultimately best-effort because hardware may not honor every persistence request. [Apple, `fsync(2)`](https://developer.apple.com/library/archive/documentation/System/Conceptual/ManPages_iPhoneOS/man2/fsync.2.html) [Apple, `fcntl(2)`](https://developer.apple.com/library/archive/documentation/System/Conceptual/ManPages_iPhoneOS/man2/fcntl.2.html)

Hashing after a flush and re-read provides strong application-level evidence that the mounted volume returns the intended bytes. It cannot prove that every USB controller has committed every cached bit against sudden power loss. That final risk is why OS-confirmed safe removal remains a separate step.

Publishing two files cannot be made one atomic filesystem transaction on FAT32 or exFAT. Temporary names and a local export record make interruption recoverable, but the app must still detect and repair an incomplete pair on a later export.

## What “safe removal” can honestly mean

After export verification, close every file and directory handle owned by Song Hub. Then:

- **macOS:** request an ordinary Disk Arbitration unmount followed by eject; never use the force-unmount option. Apple’s API reports completion asynchronously. [Apple, `DADiskUnmount`](https://developer.apple.com/documentation/diskarbitration/dadiskunmount%28_%3A_%3A_%3A_%3A%29) [Apple, `DADiskEject`](https://developer.apple.com/documentation/diskarbitration/dadiskeject%28_%3A_%3A_%3A_%3A%29)
- **Windows:** request safe removal for the mapped local device instance with `CM_Request_Device_EjectW`. The function returns success or a Plug and Play veto reason; some calling contexts require additional privileges. [Microsoft, `CM_Request_Device_EjectW`](https://learn.microsoft.com/en-us/windows/win32/api/cfgmgr32/nf-cfgmgr32-cm_request_device_ejectw)

Windows 10 version 1809 and later defaults external storage to “Quick removal,” but users can select “Better performance,” which enables write caching and requires the Safely Remove Hardware process. Song Hub should not assume the policy. [Microsoft, “Manage default media removal policy”](https://learn.microsoft.com/en-us/windows/client-management/client-tools/change-default-removal-policy-external-storage-media)

The UI state machine should be:

- **Export verified:** both files passed destination read-back verification.
- **Ejecting:** the OS request is pending.
- **Safe to unplug:** the OS reported successful eject/unmount and the mount is no longer available.
- **Removal not confirmed:** the OS request failed, was vetoed, timed out, or is unsupported. Keep “Export verified” visible and direct the user to Finder’s Eject or Windows’ Safely Remove Hardware.

The app must never display “Safe to unplug” merely because copying or hashing finished.

## MVP acceptance checks

The USB export feature is decision-complete when an implementation can demonstrate:

- only eligible FAT32/exFAT removable targets are offered by default;
- filesystem, free space, read-only state, and volume identity are rechecked immediately before writing;
- a generated Traditional Chinese name cannot escape the selected volume or violate the conservative naming policy;
- the MP3 and LRC always receive the same sanitized stem and a shallow artist-folder layout;
- identical exports are idempotent, conflicts are suffixed by default, and replacement is pair-wise and explicit;
- disconnecting during either temporary copy leaves no false success state and is recoverable;
- corruption injected into either destination file fails hash verification;
- eject success and eject veto produce distinct, truthful messages;
- no workflow formats, repairs, partitions, or erases a drive;
- car lyric display is described as optional and car-specific.
