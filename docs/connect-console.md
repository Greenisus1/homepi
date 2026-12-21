# Raspberry Pi Connect on a console-only Home Pi

Home Pi is a text console. Raspberry Pi Connect is installed for remote shell
access. Screen sharing stays off while no Wayland desktop is running.

The 1.1.7 drop-in skips `rpi-connect-wayvnc.service` when neither
`wayland-0` nor `wayland-1` exists, so Connect does not fail and retry.
Home Pi 1.1.10 also installs the `rpi-connect` package when apt can reach
the Raspberry Pi archive, enables linger for the `homepi` login, and boots
to the console instead of a desktop.

## Apply after this change is merged

On the Pi:

```sh
sudo hpupdate --auto
sudo reboot
```

After the reboot, sign in to Connect as `homepi` if it is not already signed in:

```sh
rpi-connect on
rpi-connect status
```

Run those two commands as `homepi`, without sudo. A remote shell from
connect.raspberrypi.com is the supported Connect path on this console system.

## Verify on the Pi

- The graphical desktop does not start. tty1 shows the console login or Home launcher.
- `rpi-connect` is installed.
- With no desktop, `rpi-connect on` can succeed, the main Connect service stays
  active, and WayVNC stays inactive because its Wayland condition is unmet.
- Fan control is active. The watchdog stays off unless it is turned on later.

## Validation limits

Package install and systemd behavior have to be confirmed on the Pi. The
development machine can check the update files, checksums, and scripts, but it
cannot sign the Pi in to Raspberry Pi Connect.
