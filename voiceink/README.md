# VoiceInk

My dictation setup for [VoiceInk](https://github.com/Beingpax/VoiceInk) on macOS.

## Settings

- Local transcription runs on NVIDIA Parakeet TDT 0.6B v3.
- Post-processing runs on Anthropic Claude Haiku (`claude-haiku-5-5`) with `casual-prompt.txt`.
- Audio input is pinned via Custom Device to the desk USB mic (paired with Vorssaint input priority).
- Primary shortcut is mouse `button6` in push-to-talk mode (PCsensor foot pedal flashed with `footswitch -b mouse_middle`, then remapped from `button3` to `button6` in `../karabiner/karabiner.json`).
- Secondary shortcut is Right Option in hybrid mode when away from the desk.
- Clipboard and screen capture context stay off.
- Audio recordings and transcript history auto-delete after 24 hours.

## Files

- `casual-prompt.txt` holds the post-processing prompt with sample inputs for chat and coding agents.
- `vocabulary.txt` lists a selection of custom terms passed to the post-processor.
- `replacements.json` shows a few deterministic pre-LLM word replacements (common Parakeet misses and `$skill` triggers for T3 Code).
