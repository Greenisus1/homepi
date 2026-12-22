# USB memory

Home Pi can use free space on a USB drive as extra memory. This is swap. Linux moves idle data onto the drive when RAM fills up. It is slower than real RAM, and heavy use wears the drive.

```sh
python3 apps/usb-ram/usb_ram.py
```

The app lists USB drives, asks before it starts, and never formats the drive. Files already on the drive stay. Turning it off removes the swap file.

The drive must already be mounted. Starting and stopping swap needs administrator rights.
