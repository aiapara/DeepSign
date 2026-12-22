# Rooms and Meta Ray-Ban Display

## Session rooms

Every conversation now runs in an isolated room. A room ID is carried in the URL
and used by both WebSocket roles:

- Display/caption clients connect to `/ws/display/<room-id>`.
- Microphone clients connect to `/ws/audio/<room-id>`.
- Transcripts, pose blobs, and reset controls are delivered only to display
  clients in that same room.

Opening `/` or `/speak` without a room redirects to a fresh private session such
as `/speak?room=7d2f...`. Use the same room ID on every device that should share
one conversation:

```text
https://<your-domain>/speak?room=<room-id>
https://<your-domain>/glasses?room=<room-id>
```

The `/speak` page shows a pairing panel with a QR code for the matching
`/glasses` room link. It also keeps a copyable manual glasses link as a fallback.
Tokenized QR/copy links expire if the room is gone or the pairing token ages
out; legacy `/glasses?room=<room-id>` URLs still work for manual testing.

For programmatic pairing, `GET /api/sessions/new` returns a fresh room ID plus
matching client URLs, and `GET /api/sessions/<room-id>/pairing` returns the
tokenized glasses link and QR SVG URL. During migration, older WebSocket clients
can still use `/audio?room=<room-id>` and `/?room=<room-id>`, but clients without
a valid room are rejected instead of joining a global pool.

## Open on Meta Ray-Ban Display glasses (Web App)

Meta Ray-Ban **Display** glasses run standalone Web Apps loaded by URL through
the Meta AI app. There are two ways to use the app:

| Page | Where it runs | Purpose |
| --- | --- | --- |
| `/glasses?room=<id>` | Meta Ray-Ban Display | Capture **and** display: tries the on-glasses mic, signs the avatar + captions |
| `/speak?room=<id>` (or `/`) | Phone/laptop browser | Companion mic page (fallback / second speaker) |

Both must use the same room ID to participate in the same conversation. A bare
`/glasses` URL creates its own isolated room, which is safe but not paired with a
phone unless the room ID is shared.

**On the mic:** Meta's current [Web Apps docs](https://wearables.developer.meta.com/docs/develop/webapps/build)
still list **Microphone** under *Unsupported Capabilities* for the Web App path
(mic/camera are documented as native Device Access Toolkit only). The `/glasses`
page nonetheless requests the mic directly via `getUserMedia` from a user gesture
(the **Start** press, as the docs require for permission prompts):

- If your glasses firmware exposes the mic, it captures and signs **fully on-device**.
- If the runtime blocks it, the page falls back to **display-only** and prompts
  you to open `/speak` on your phone.

The `/glasses` page follows the platform constraints: fixed **600×600** viewport,
no scrolling, black background (renders transparent on the waveguide) with bright
high-contrast UI, **88px** minimum targets, and **arrow-key/Enter** D-pad focus
navigation between the focusable **Start** and **Reset** controls (Neural Band /
captouch). It auto-connects and auto-reconnects.

### Load it on the glasses

1. Deploy over **HTTPS** (Railway already does this).
2. In the **Meta AI app** → Settings → App Info, tap the version number **5×** to enable **Developer Mode**.
3. Open `https://<your-railway-domain>/speak` on a phone/laptop first. It will
   redirect to `https://<your-railway-domain>/speak?room=<room-id>` and show the
   pairing QR code.
4. Scan the QR code from the glasses/secondary device. If QR scanning is not
   available, use **Copy link** and enter the matching glasses URL manually:
   ```
   https://<your-railway-domain>/glasses?room=<room-id>
   ```
5. On the glasses, focus **Start** (D-pad) and press **Enter** to grant mic permission and begin signing on-device. If the mic is blocked, keep the matching `https://<your-railway-domain>/speak?room=<room-id>` page open on your phone, tap **Start**, and speak — the glasses sign in real time.

> Requirements (Meta docs): glasses software **v125+**, Meta AI app **v272+**.
> You can preview `/glasses` in a desktop browser sized to 600×600 before loading it on-device.
