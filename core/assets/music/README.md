# Local Royalty-Free Music Library

Drop CC0 or royalty-free `.mp3` / `.wav` instrumental music beds here for zero-API-cost `audio-sfx` scoring (`brands/<client>/assets/music/` takes precedence for client-exclusive beds).

## Adding a Track

1. Place the audio file inside `core/assets/music/` (e.g. `founder-pulse-120.wav`).
2. Register it in `catalog.json` under `"tracks"` using the schema below:

```json
{
  "id": "founder-pulse-120",
  "file": "founder-pulse-120.wav",
  "mood": "driving minimal documentary pulse",
  "bpm": 120,
  "energy": "medium",
  "license": "CC0"
}
```

## How `audio-sfx` Consumes This Library

- **Tier 1:** `audio-sfx` checks `brands/<client>/assets/music/` first, then `core/assets/music/catalog.json`, preferring `115–124 BPM` driving beds for founder/tech mini-documentaries, and loops/trims with FFmpeg crossfades plus act-based volume automation.
- **Tier 2:** When `"tracks"` is empty or no track matches, `audio-sfx` invokes `.venv\Scripts\python.exe -m core.procedural_music` to synthesize a deterministic `118–122 BPM` rhythmic documentary pulse.
