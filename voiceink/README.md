# VoiceInk

Example setup for [VoiceInk](https://github.com/Beingpax/VoiceInk) on macOS. The names and phrases below are fictional.

1. Select Parakeet TDT 0.6B v3 for local transcription.
2. Enable post-processing with a model such as Claude Haiku and paste the contents of `casual-prompt.txt` into a custom prompt. The model provider receives the transcript.
3. Add terms from `vocabulary.txt` to the custom vocabulary, replacing the sample names with your own. Use `replacements.json` as a reference for phrases that consistently come out wrong. These replacements run before post-processing.
4. For hands-free push-to-talk, set the pedal to middle click and use the [Karabiner rule](../karabiner/karabiner.json) to map it to `button6`. Match the device IDs to your pedal, then bind `button6` in VoiceInk.

Try dictating "open the change log in pebble desk". The expected result is `open the change log in PebbleDesk`.
