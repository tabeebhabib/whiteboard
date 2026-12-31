# Whiteboard

An endless whiteboard for your computer that you can also draw on from your phone. What you draw on the phone shows up on the computer as you draw it.

Everything stays between your devices, over your own Wi-Fi. There is no account, and your boards are saved only on your computer.

## Install

| Your computer | Download |
|---|---|
| **Windows** | [Whiteboard.exe](../../releases/latest/download/Whiteboard.exe) |
| **Mac with an Apple chip** (M1 or newer) | [Whiteboard-Mac-Apple-chip.zip](../../releases/latest/download/Whiteboard-Mac-Apple-chip.zip) |
| **Mac with an Intel chip** | [Whiteboard-Mac-Intel.zip](../../releases/latest/download/Whiteboard-Mac-Intel.zip) |

Not sure which Mac you have? Open the Apple menu and choose **About This Mac**.

The app is not registered with Microsoft or Apple, so your computer warns you the first time you open it.

### Windows
1. Open the downloaded `Whiteboard.exe`.
2. If you see "Windows protected your PC", choose **More info**, then **Run anyway**.
3. If Windows asks about network access, allow **private networks**. Your phone cannot connect without this.

### Mac
1. Open the downloaded zip, then drag **Whiteboard** to your **Applications** folder.
2. Open it. When the Mac says it could not verify the app, choose **Done**.
3. Go to **System Settings > Privacy & Security**, scroll down, and choose **Open Anyway** next to Whiteboard.
4. If the Mac asks to find devices on your local network, choose **Allow**.

## Draw from your phone
1. Connect the phone to the **same Wi-Fi** as the computer.
2. Click **Phone** at the top of the whiteboard and scan the code.
3. Draw. Moving and zooming on the phone moves the computer's view too.

Keep the small Whiteboard window open while you draw. Closing or quitting it stops the board.

## If the phone cannot connect
- Check that it is not on mobile data or a guest network.
- Turn off any VPN on the computer and the phone.
- Scan the code again. The computer's address can change.
- Some school, office and hotel networks stop devices from reaching each other.

## Privacy
Only devices that opened your secret link can see your boards, so do not share the code. The link is not encrypted: use it on a network you trust, not on public Wi-Fi.

Boards are kept in `~/Library/Application Support/Whiteboard` on a Mac and `%LOCALAPPDATA%\Whiteboard` on Windows. Updating the app does not remove them.

## Run it from the code
With Python 3 installed: `python3 wifi.py`. To build the Mac app: `bash mac/build.sh`.
