# Our Own Kling — Local AI Video Plan

Goal: Kling/Hanuman-level anime detailing, generated locally, unlimited, no watermark, no per-clip cost, same Meera every episode.

## How it works
1. Muse/Ollama writes compact story JSON (scenes, narration, prompts).
2. Pipeline generates a Meera reference/keyframe image per scene (consistent character sheet).
3. Local open video model animates each keyframe: image-to-video, 5s clips, 9:16.
4. Pipeline stitches clips, adds Heart voice, captions, music, thumbnail, metadata.
5. QC contact sheet before showing/publishing. AI disclosure on upload.

## Model choices (Dec 2026)
- Wan 2.2 TI2V-5B (Alibaba, Apache-2.0): 720p text/image-to-video, ~24GB VRAM full, ~11-16GB quantized/offload in ComfyUI. Best licence, strong community.
- HunyuanVideo 1.5 (Tencent): 480/720p, ~14GB with offloading, fast distilled checkpoint. Community licence limits.
- LTX-2/2.5 (Lightricks): video+audio, very fast, wants 24-32GB+.
- FramePack: image-to-video on ~6GB VRAM, long clips, lower quality.
- Frontend: ComfyUI (free) on Windows/Linux, driven by our Python pipeline via its API.

## Hardware tiers
- 24-32GB VRAM (RTX 4090/5090): Wan 2.2 5B at 720p, ~5-9 min per 5s clip.
- 16GB: HunyuanVideo 1.5 / quantized Wan, slower.
- 8-12GB: FramePack / quantized small models, draft quality.
- No GPU (current Muse VM): rig pipeline only (Meera v3).

## Phases
1. Now: publish/test with rig v3; Kling free clip as quality target (36 credits left, watermarked, non-commercial).
2. Windows PC phase (~2-3 weeks from 2026-12-23): install ComfyUI + Wan 2.2, generate Meera test clip, compare vs Kling.
3. Integrate: pipeline scene JSON -> keyframes -> ComfyUI API -> stitch/captions/voice.
4. Character consistency: fixed Meera reference set + seed + LoRA if needed.

## Costs
Software/models free. Only hardware/electricity. No subscriptions. Any purchase needs Sankareswaran's explicit approval for exact item/amount.
