# Image2 Video Project

Put `storyboard.json` and `asset_prompts.md` in `input/`, then run:

```powershell
python scripts/video_pipeline.py prepare-assets .
python scripts/video_pipeline.py generate-assets . --dry-run
python scripts/video_pipeline.py prepare-videos .
python scripts/video_pipeline.py generate-videos . --dry-run
```
