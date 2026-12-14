# Sunrise on the chat home page — design (short)

**Why:** the owner wants the first thing people see in the app to feel alive: a mountain at dawn, like Mount
Fuji or Everest, with the sun rising over it, animated.

**What (approved 2026-12-14):**
- Only on the empty New chat page, behind the greeting and the question box. Gone as soon as a conversation
  starts, so answers stay easy to read.
- On load (~6 s): deep-blue sky with twinkling stars → the sun rises from behind the mountain → the sky goes
  blue → violet → orange-pink, the stars fade, the snow cap of the peak catches gold light.
- After that: the sun stays with a soft glow; low mist drifts slowly near the mountain. Nothing else moves.
- One large, clean cone-shaped peak in the middle with a snow cap; two or three lower blue ridges in front.
- "Good morning" and the question box stay on top and readable on phone and desktop.
- People with "reduce motion" switched on see the finished sunrise, with no animation.

**Approaches:** (1) drawn in code as SVG + CSS animation — chosen: light, sharp on every screen, can animate, no
photo licence; (2) a real photo — rejected: cannot animate the sunrise, heavy on phones, needs a licensed image.

**Calls made by me:** the silk-thread background on this page is replaced (two backgrounds would clash); the
drawing lives in its own component file; no new libraries.

**Left to the builder:** exact colours and timings within the above.

## Update (2026-12-14)

After seeing the Fuji version, the user asked for the look of a stock photo they liked: layered ridges fading into
morning mist under a bright sun. The photo itself is not used (licensed, watermarked, and a light daytime image);
the scene is redrawn in code in that style: 7 ridge layers, pale and hazy far away, deep blue-green up front, drifting
mist between them, a white sun with slowly turning rays. Load sequence: night and stars fade, the sun climbs from
behind the far ridges. Text on the bright sky gets a soft shadow (`bsm-on-scene`).

## Update 2 (2026-12-14): cargo ship

The user then asked to replace the mountains with a scene in the style of a holographic ship-inspection UI they
showed: a cargo ship carrying Bhaskar Silk Mills containers. Drawn in code (`components/HomeScene.tsx`), not copied:
a top-down ship on a dark sea in cyan wireframe, "BHASKAR SILK MILLS PVT LTD" painted on the hull and "BHASKAR SILK
MILLS" on the containers, one container highlighted orange with target marks. The ship sails in on load; afterwards
the sea flows past, the wake trails, the ship rocks gently and a scan line sweeps the deck. The scene now stays behind
the whole chat (not just the empty page) under a dark veil once a conversation starts, so answers stay readable.
