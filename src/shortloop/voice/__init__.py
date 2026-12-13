"""Text to speech with word timings."""

from shortloop.voice.base import Voice, estimate_word_timings, spoken_tokens, wav_duration

__all__ = ["Voice", "estimate_word_timings", "spoken_tokens", "wav_duration"]
