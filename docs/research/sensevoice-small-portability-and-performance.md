# SenseVoice Small portability and performance for Song Hub

Date: 2026-07-24  
Decision ticket: [Verify SenseVoice Small portability and performance](https://github.com/BrianWong05/song-hub/issues/12)

## Answer

Use SenseVoice Small for the MVP, but run it through a pinned, long-lived **FunASR Python worker on CPU**, not through the currently lighter GGUF or packaged ONNX wrappers.

The Python implementation is the only official path that currently satisfies all of Song Hub's requirements at once:

- it recognizes Cantonese (`yue`);
- it accepts long audio through FunASR's VAD pipeline;
- it can return CTC-aligned token/word timestamps; and
- its PyTorch base is installable on both macOS and Windows.

The native GGUF runtime is attractive for a later packaging improvement because it has self-contained macOS arm64 and Windows x64 binaries and a roughly 235 MB Q8 model. It cannot replace the Python worker yet because timestamps are still listed as roadmap work. The official `funasr-onnx` wrapper is also not a drop-in replacement: it computes CTC logits but returns decoded text only.

This is a feasible MVP dependency, not a zero-risk one. Official speed evidence makes Song Hub's 60-second wall-clock budget look comfortable on a normal CPU, but the published CPU benchmark is Mandarin speech, excludes model loading, and does not measure sung Cantonese over background music. Release acceptance therefore needs a small user-owned Cantonese-song corpus on the actual macOS and Windows reference machines.

## Recommended integration contract

Run one resident `SenseVoiceVerifier` worker with a tested, exact dependency lock:

```text
FunASR 1.3.28
SenseVoiceSmall checkpoint revision 3847d57b6bdf2dd8875cb1508d2af43d80a16bf7
Python 3.11 or 3.12
CPU baseline
language="yue"
output_timestamp=true
use_itn=false
FSMN-VAD with segments no longer than 30 seconds
```

Song Hub should convert the selected MP3 to timeline-preserving mono 16 kHz WAV before invoking the worker. Keeping the process alive amortizes model loading across Download Jobs. Download the model once into the local application cache and record the model revision in Lyrics Resolution provenance.

The Speech Aligner interface should return:

- recognized units and their start/end times;
- model and dependency versions;
- analyzed audio interval and duration;
- inference duration and timeout status; and
- optional posterior-derived scores if Song Hub later adds them.

SenseVoice's official result currently contains `text`, `timestamp`, and `words`, but no per-token confidence field. Song Hub must not describe the stock API as returning calibrated confidence. Its automatic decision evidence should come from ordered text similarity, anchor coverage, fitted offset/scale, and residual error; an adapter extension may summarize CTC posteriors as an additional non-calibrated signal.

This preserves the approved product rule: provider lyrics remain authoritative and STT is only verification evidence.

## Capability evidence

The released SenseVoiceSmall checkpoint explicitly supports Mandarin, Cantonese, English, Japanese, and Korean. The official long-audio example composes it with FSMN-VAD, while direct model inference is limited to inputs of 30 seconds or less. The VAD path is therefore the correct one for songs. [SenseVoice README at commit `526ae47e`](https://github.com/QwenAudio/SenseVoice/blob/526ae47e244dd7fa9a99b55940739ae41a426cb1/README.md)

The current FunASR implementation maps `yue` to a language token, reads `output_timestamp`, performs CTC forced alignment, and returns paired `timestamp` and `words` arrays. Its time conversion advances in 60 ms encoder frames, so these are approximate recognition anchors rather than karaoke-grade syllable timing. [FunASR SenseVoice implementation at commit `19a903fa`, lines 971–1080](https://github.com/modelscope/FunASR/blob/19a903fa87a9b866d6ade5979b9e04b8ad72e3bc/funasr/models/sense_voice/model.py#L971-L1080)

The timestamps are forced against SenseVoice's own decoded tokens, not against the provider's complete lyric text. Song Hub still needs its planned ordered fuzzy matcher to map those observations to authoritative lyric lines.

The official ONNX wrapper currently reduces the same CTC logits to token IDs and returns decoded strings only. Using it for timestamps would require owning a custom CTC alignment implementation and maintaining parity with FunASR; that is unnecessary MVP risk. [FunASR ONNX wrapper at commit `19a903fa`, lines 147–196](https://github.com/modelscope/FunASR/blob/19a903fa87a9b866d6ade5979b9e04b8ad72e3bc/runtime/python/onnxruntime/funasr_onnx/sensevoice_bin.py#L147-L196)

## Portability and packaging

| Path | macOS | Windows | Model/package shape | Timestamp fit |
|---|---|---|---|---|
| FunASR + PyTorch | Supported through pip; PyTorch documents macOS 10.15+ and Python 3.9–3.12 | Supported through pip; PyTorch documents Windows and Python 3.9–3.12 | Original checkpoint is about 944 MB; Python/Torch dependencies add substantial install size | **Yes** — use for MVP |
| `funasr-onnx` + ONNX Runtime CPU | ONNX Runtime has an official CPU package | ONNX Runtime has an official CPU package; Visual C++ runtime is required | Lighter runtime and quantized export are available | **No, not from the stock wrapper** |
| FunASR llama.cpp/GGUF | Official prebuilt binary for macOS arm64; other Mac targets require a source build | Official portable, AVX2, Vulkan, and CUDA Windows x64 assets | Self-contained binary; Q8 weights about 235 MB, f16 about 470 MB, plus VAD | **No — timestamps remain roadmap work** |

PyTorch's own installation page is the platform-support basis for the Python route. It recommends Python 3.9–3.12 on macOS, supports CPU installation on Windows, and notes Windows Python 3.9–3.12. [PyTorch “Start Locally”](https://docs.pytorch.org/get-started/locally/)

The current FunASR release publishes a universal Python wheel and also attaches native runtime assets for macOS arm64 and Windows x64 variants. Those native assets prove the model is portable, but the absence of macOS x64 and Windows arm64 release assets means those architectures should not be silently promised. [FunASR 1.3.28 release](https://github.com/modelscope/FunASR/releases/tag/v1.3.28)

The original Hugging Face checkpoint occupies about 944 MB and includes a 936 MB PyTorch weight file. The GGUF model card lists roughly 235 MB Q8 and 470 MB f16 variants. [SenseVoiceSmall checkpoint tree at revision `3847d57b`](https://huggingface.co/FunAudioLLM/SenseVoiceSmall/tree/3847d57b6bdf2dd8875cb1508d2af43d80a16bf7), [SenseVoiceSmall-GGUF model card at revision `90c1c619`](https://huggingface.co/FunAudioLLM/SenseVoiceSmall-GGUF/blob/90c1c61912018b70ada0fcc024ea24aca62f2e63/README.md)

The current native SenseVoice README says a 44-second clip encodes in about 1.3 seconds on CPU, but it also lists timestamps as roadmap work. [Native SenseVoice runtime at commit `19a903fa`](https://github.com/modelscope/FunASR/blob/19a903fa87a9b866d6ade5979b9e04b8ad72e3bc/runtime/llama.cpp/sensevoice/README.md)

## Sixty-second analysis budget

FunASR's official CPU benchmark reports SenseVoiceSmall at about 20× real time on eight CPU threads, with model loading excluded. At that rate, 60 seconds of audio is roughly 3 seconds of inference and a four-minute song is roughly 12 seconds. The same document says the benchmark inputs are 44–60-second Mandarin speech clips and that VAD is part of the system. [FunASR CPU benchmark at commit `19a903fa`](https://github.com/modelscope/FunASR/blob/19a903fa87a9b866d6ade5979b9e04b8ad72e3bc/runtime/llama.cpp/BENCHMARKS.md)

Those numbers support, but do not prove, Song Hub's target:

- the benchmark uses eight threads, while the product's minimum reference host has four cores;
- Python/PyTorch packaging is not the measured GGUF runtime;
- model startup, model download, audio conversion, lyric matching, and persistence are excluded;
- the benchmark is Mandarin speech rather than Cantonese singing; and
- no official peak-RAM figure was found for this exact Python pipeline.

The correct interpretation is therefore “likely practical with a warm worker,” not a guaranteed runtime. The first-run model download must be outside the per-track 60-second budget.

## Required release gates

Before treating SenseVoice as production-ready, run the same acceptance harness on at least one Apple-silicon Mac and one Windows x64 CPU-only machine with four or more cores and 8 GB RAM:

1. Cold start and warm start using the exact dependency lock.
2. Full-length, user-owned Cantonese studio, live, and music-video recordings.
3. Wall-clock time for conversion, VAD, inference, and adapter serialization.
4. Peak resident memory and disk/cache size.
5. Timestamp-anchor coverage and residual error against known synchronized lyrics.
6. Timeout/crash behavior: the MP3 remains valid and Lyrics Resolution becomes `needs_review`.

Acceptance should require the complete automatic analysis path to finish within 60 seconds on both reference machines. Quality acceptance should be based on Song Hub's existing conservative line-alignment thresholds, not raw transcript correctness alone.

## Licensing

The SenseVoice and FunASR source code is MIT-licensed. The model weights are not simply MIT or Apache: the official SenseVoiceSmall model card links to the custom **FunASR Model Open Source License Agreement**. It permits use, copy, modification, and sharing, but requires source/author attribution and retention of the relevant model name. [SenseVoice source license](https://github.com/QwenAudio/SenseVoice/blob/526ae47e244dd7fa9a99b55940739ae41a426cb1/LICENSE), [FunASR model license at commit `19a903fa`](https://github.com/modelscope/FunASR/blob/19a903fa87a9b866d6ade5979b9e04b8ad72e3bc/MODEL_LICENSE)

The GGUF repository labels itself Apache-2.0, but its weights are converted from SenseVoiceSmall. Song Hub should not treat that label as erasing the original model terms. Whether it downloads or bundles weights, include the FunASR model attribution and license in an About/Licenses view and in distributed notices.

For this user's private, noncommercial local use, the stated model license permits the intended use. This does not change the separate rights and terms governing downloaded songs or lyrics.

## Architecture consequence

The architecture ticket can proceed with these constraints:

- place SenseVoice behind a replaceable `SpeechAligner` boundary;
- implement the first adapter as a resident FunASR 1.3.28 CPU worker;
- use exact model/dependency revisions and first-run cached download;
- never let STT startup, timeout, or failure fail a completed Download Job;
- expose timing anchors, not authoritative lyrics or calibrated confidence;
- retain the native GGUF backend as a future packaging option only after its official runtime exposes timestamps; and
- do not select the stock ONNX wrapper unless the project intentionally accepts ownership of CTC timestamp alignment.

No further architecture decision is blocked on basic SenseVoice portability. The remaining uncertainty is an implementation acceptance test: sung-Cantonese quality, warm/cold wall-clock time, and peak memory on the chosen four-core/8 GB macOS and Windows reference hosts.
