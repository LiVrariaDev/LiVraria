# 画像の元データ

ビルドに含まれない、作り直し用の元データを置く。

- `bg_original.jpg`: 背景の元の写真（4000×5600）。`frontend/public/bg.jpg` は、これを 16:9 に中央で切り抜いて 1920×1080・品質 85 にしたもの（画面ではどれも中央で切り抜いて表示しているため、見える範囲は同じ）

```bash
convert assets-src/bg_original.jpg -gravity center -crop 4000x2250+0+0 +repage \
  -resize 1920x1080 -quality 85 -strip -interlace JPEG frontend/public/bg.jpg
```

`bg.jpg` を変えたら、サブ画面の動画も作り直す（`scripts/encode_videos.sh`、[frontend/README.md](../frontend/README.md)）。
