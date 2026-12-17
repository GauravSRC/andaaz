# Kumbakonam chai pour

**Licensed cooking footage with added synthetic Hindi narration — demonstration fixture.**

[Arian Zwegers, Making chai in Kumbakonam](https://commons.wikimedia.org/wiki/File:Making_chai_in_Kumbakonam.ogv) · [CC BY 2.0](https://creativecommons.org/licenses/by/2.0/) · [Original Ogg Theora](https://upload.wikimedia.org/wikipedia/commons/f/fe/Making_chai_in_Kumbakonam.ogv). Commons records the review of the [Flickr source](https://www.flickr.com/photos/azwegers/6848234326/). The license covers reuse with credit. No endorsement, personal consent or participation in the pilot is implied.

## What the clip shows

The vendor pours tea back and forth and presents the glass. This excerpt shows a serving technique. The ingredients, original quantities and brewing method cannot be established. The crop excludes faces and the original soundtrack is removed. The added narrator does not represent the vendor.

The [preparation script](../scripts/prepare_chai.py) decodes from the beginning, selects 11.0–26.9 seconds, removes the black bars and upper picture with a 260 × 220 crop at (190, 206), slows the picture to half speed and resizes it to 780 × 660 at 30 fps. It adds [Kokoro v1.0](https://huggingface.co/hexgrad/Kokoro-82M) synthetic Hindi speech (Apache 2.0 weights, hf_alpha, speed 0.92) using [kokoro-onnx](https://github.com/thewh1teagle/kokoro-onnx). Voice and model files remain local. FFmpeg normalizes speech and encodes H.264/AAC with fast start. The first line begins at 2.5 seconds while the first transfer is already underway. All times below refer to the slowed derivative.

| Start | Added narration |
| ---: | --- |
| 2.50 s | अब गिलास में थोड़ी चाय डालें। |
| 9.00 s | चाय को एक बर्तन से दूसरे बर्तन में डाल कर मिलाएँ। |
| 18.00 s | फिर से ऊपर से चाय डालें। |
| 25.00 s | अब चाय का गिलास सामने रख कर परोसें। |

## Rebuild and check

Use FFmpeg on PATH and a separate environment for the optional voice tools. The standard development environment runs the benchmark. Only the rendered MP4 enters the pipeline. The benchmark checks anchor words and timing after inference.

```powershell
uv venv .andaaz/voice --python 3.12
uv pip install --python .andaaz/voice/Scripts/python.exe kokoro-onnx==0.6.1
.andaaz/voice/Scripts/python.exe scripts/prepare_chai.py
python scripts/benchmark.py .andaaz/demo-media --chai-offset
```

The script verifies all downloads. Keep the embedded credit and sibling `credits.json` with any copy. Encoder versions and speech synthesis can change output bytes. The app recognizes the exact release derivative by hash for its license notice. A different file requires independent review of permissions.

| Ignored file under `.andaaz/demo-media/` | SHA-256 of this run |
| --- | --- |
| `chai.ogv` | `d9b100e6f3aa69c8a36f0394453e7e2e73280252b35b4c782fac84b3dc241842` |
| `source.mp4` · 31.60 s · 6,833,990 bytes | `405892cef3ee54cfa962eaeecf0b4837b3e1991a06bbc5943b9fc8322f476a9c` |

The public twenty-second illustrated masala chai sample is separate. It has no recorded speech and uses scripted evidence.
