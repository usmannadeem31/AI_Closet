# Fixed reference assets

`person.png` is an unchanged copy of CatVTON's demonstration image:
`resource/demo/example/person/men/model_5.png`, from commit
7818397f25613beedb3d861a34769f607cfcf3b1.
Source: https://github.com/Zheng-Chong/CatVTON
The upstream demo attributes its person examples to OOTDiffusion and OutfitAnyone.
CatVTON is published under CC BY-NC-SA 4.0; see TRYON_README.md.

`upper-mask.png` is a hand-defined region for this image only (768 × 1024).
White pixels allow shirt synthesis. Black pixels preserve the reference image.
The worker resizes both consistently, feathers inside the mask and composites
onto the original. The reference is reused on every generation.

`demo-jersey.jpg` is an unchanged CatVTON example garment from
`resource/demo/example/condition/upper/23255574_53383833_1000.jpg` at the same
revision. The upstream demo credits its garment examples to Internet sources.
It is included as an attributed research demonstration asset.
