# Phone setup (Termux:API and ADB)

You do the pairing steps yourself on the phone. Claude never does them.

## Level 2: Termux:API
1. Install the Termux:API app from the same source as Termux (F-Droid or GitHub).
2. In Termux (`~ $`): `pkg install termux-api`
3. In Debian: `ls /data/data/com.termux/files/usr/bin | grep termux-`
4. `python3 fcc-pack/fcc-tools/scripts/phone.py doctor` should now list the tools.

## Level 3: ADB wireless debugging
1. Settings > About phone: tap Build number 7 times. Then Developer options > Wireless debugging: on.
2. In Debian: `apt install adb`
3. Wireless debugging > Pair device with pairing code. In Debian: `adb pair 127.0.0.1:<pair port>` and type the code.
4. Use the port shown on the main Wireless debugging screen: `phone connect <port>`.
5. Set a passphrase once with `phone setpin`, then `phone arm 30` (typed by you, in a real terminal).
6. `phone disarm` when done. Turn Wireless debugging off when you do not need it.
