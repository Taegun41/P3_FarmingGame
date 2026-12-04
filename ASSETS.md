# 에셋 목록과 라이선스

이 팩의 에셋은 던지기 소리 두 개(아래 효과음 표 참고)를 빼면 모두 **CC0 (Creative Commons Zero, public domain)** 입니다.
출처 표기 없이 수정하고, 공개하고, 상업적으로도 쓸 수 있습니다.
그래도 보고서와 발표 자료에 출처를 적어 주면 좋습니다.

## 3D 모델 (Kenney, kenney.nl)

| 폴더 | 키트 (버전) | 개수 | 내용 | 받은 곳 |
|---|---|---:|---|---|
| `assets/models/mini-characters` | Mini Characters (2.0) | 43 | 캐릭터 20명(skinned, 애니메이션 32개), 무기, 방패, 보조기구 | https://kenney.nl/assets/mini-characters |
| `assets/models/cube-pets` | Cube Pets (2.0) | 24 | 동물 24종(부위별 rigid 애니메이션 8개: idle, walk, run, eat, dance, gesture 등) | https://kenney.nl/assets/cube-pets |
| `assets/models/city-kit-suburban` | City Kit Suburban (2.0) | 40 | 주택 21종, 진입로, 울타리, 길, 나무 | https://kenney.nl/assets/city-kit-suburban |
| `assets/models/car-kit` | Car Kit (3.1) | 50 | 승용차, 트럭, 카트, 바퀴, 부서진 부품 | https://kenney.nl/assets/car-kit |
| `assets/models/nature-kit` | Nature Kit (2.1) | 329 | 나무, 바위, 꽃, 절벽, 다리, 텐트, 캠프파이어 | https://kenney.nl/assets/nature-kit |
| `assets/models/city-kit-roads` | City Kit Roads (2.2) | 95 | 도로 타일(직선, 교차로, 횡단보도, 곡선, 다리), 가로등, 신호등, 표지판, 전봇대 | https://kenney.nl/assets/city-kit-roads |
| `assets/models/city-kit-commercial` | City Kit Commercial (2.1) | 41 | 상가 건물, 고층 빌딩, 차양, 파라솔 | https://kenney.nl/assets/city-kit-commercial |

- 키트마다 `Preview.png`(전체 미리보기)와 원본 `License.txt`가 들어 있습니다.
- 원본 키트에는 FBX, OBJ 형식도 있습니다. 이 팩에는 GLB만 넣었습니다.
- **Nature Kit 보정:** 원본 GLB는 색 값(baseColorFactor)을 sRGB로 저장하고 metallic을 1로 두어 glTF 규격과 맞지 않습니다. 그대로 쓰면 three.js에서 금속처럼 어둡게 보입니다. 이 팩의 파일은 색 값을 linear로 바꾸고 metallic을 0으로 고친 것입니다. 각 파일의 `asset.extras.p3_fixed`에 그 기록이 있습니다.
- **크기 단위가 키트마다 다릅니다.** 도로와 상가 키트는 타일 한 장이 1 단위라 배율 8(타일 8 m)을 씁니다. `scene.json`의 `kitScale`이 키트별 기본 배율입니다(캐릭터 키 약 1.7 m 기준).

## 효과음 (`assets/sounds`)

모두 mono 44.1 kHz WAV이고, 피크를 -3 dBFS로 맞추고 앞쪽 무음을 잘랐습니다. 역할별 파일과 음량은 `sounds.json`입니다.

| 파일 | 역할 | 원본 | 라이선스 |
|---|---|---|---|
| `step_grass_0..4.wav` | 잔디 위 발소리 | Kenney Impact Sounds `footstep_grass_000..004` (https://kenney.nl/assets/impact-sounds) | CC0 |
| `step_hard_0..2.wav` | 포장도로 발소리 | Kenney Impact Sounds `footstep_concrete_001..003` | CC0 |
| `bounce_0..4.wav` | 공이 땅에 튐 | Kenney Impact Sounds `impactGeneric_light_000..004` | CC0 |
| `wall_0..1.wav` | 공이 벽에 부딪힘 | Kenney Impact Sounds `impactSoft_medium_000..001` | CC0 |
| `select_0.wav` | 물체 선택 | Kenney Interface Sounds `tick_001` (https://kenney.nl/assets/interface-sounds) | CC0 |
| `move_0.wav` | 클릭 이동 | Kenney Interface Sounds `toggle_001` | CC0 |
| `bark_0..1.wav` | 강아지 짖기 | OpenGameArt "dog barking mono" by HaelDB, 0.49-0.80 s와 1.65-2.03 s 구간 (https://opengameart.org/content/dog-barking-mono) | CC0 (OGA-BY 3.0과 이중 라이선스, CC0 쪽을 따름) |
| `throw_0..1.wav` | 공 던지기 | earshot 0.4.1 소리 은행 `swish/cane`, `swish/stick`을 코드로 렌더링 (https://github.com/Leonxlnx/earshot) | earshot 코드는 MIT. 녹음이 아니라 코드로 만든 소리 |

소리는 earshot(소리를 직접 들을 수 없는 AI용 분석 도구)으로 후보를 비교해 골랐습니다. 예: 짖기 구간은 "a dog barking" 일치도 z 3.4와 3.9, 던지기는 "a fast whoosh" z 5.0. 아주 짧은 소리(발소리, 클릭)는 분류 모델이 잘 구별하지 못해 Kenney 원래 분류를 따랐습니다.

### 효과음 라이브러리 (`assets/sounds/library`, 489개, 모두 CC0)

게임에서 쓰지 않는 소리까지 원본 그대로 넣었습니다. 목록과 쓰는 법은 `assets/sounds/library/SOUNDS.md`.

| 폴더 | 원본 | 개수 |
|---|---|---:|
| `kenney-impact-sounds` | Kenney Impact Sounds, https://kenney.nl/assets/impact-sounds | 130 |
| `kenney-interface-sounds` | Kenney Interface Sounds, https://kenney.nl/assets/interface-sounds | 100 |
| `kenney-music-jingles` | Kenney Music Jingles, https://kenney.nl/assets/music-jingles | 85 |
| `kenney-digital-audio` | Kenney Digital Audio, https://kenney.nl/assets/digital-audio | 62 |
| `kenney-rpg-audio` | Kenney RPG Audio, https://kenney.nl/assets/rpg-audio | 51 |
| `kenney-ui-audio` | Kenney UI Audio, https://kenney.nl/assets/ui-audio | 51 |
| `opengameart-dog-sounds` | OpenGameArt "dog sounds" (pauliuw), "dog barking mono" (HaelDB) | 10 |

## HDRI (Poly Haven, polyhaven.com)

| 파일 | 내용 | 받은 곳 |
|---|---|---|
| `assets/hdri/kloofendal_48d_partly_cloudy_puresky_1k.hdr` | 맑은 하늘 (web 트랙 기본 환경광) | https://polyhaven.com/a/kloofendal_48d_partly_cloudy_puresky |
| `assets/hdri/venice_sunset_1k.hdr` | 해 질 녘 | https://polyhaven.com/a/venice_sunset |
| `assets/hdri/studio_small_09_1k.hdr` | 작은 스튜디오 | https://polyhaven.com/a/studio_small_09 |

## PBR 텍스처 (ambientCG, ambientcg.com)

각 폴더에 Color, NormalGL(OpenGL 방향 normal map), Roughness, AmbientOcclusion 네 장이 있습니다(1K JPG).

| 폴더 | 받은 곳 |
|---|---|
| `assets/textures/Grass001` | https://ambientcg.com/view?id=Grass001 |
| `assets/textures/PavingStones070` | https://ambientcg.com/view?id=PavingStones070 |
| `assets/textures/Planks021` | https://ambientcg.com/view?id=Planks021 |
| `assets/textures/Bricks090` | https://ambientcg.com/view?id=Bricks090 |

## 에셋을 더 쓰고 싶다면

- Kenney에는 이 밖에도 CC0 3D 키트가 많습니다(가구, 우주, 성, 음식, 플랫포머 등). 같은 스타일이라 섞어 쓰기 좋습니다.
- 다른 곳의 에셋을 쓸 때는 라이선스를 확인하고 보고서에 출처를 적으세요. CC-BY는 출처 표기가 필수입니다.

## P3에서 추가한 에셋

| 폴더 | 내용 | 출처 | 라이선스 |
|---|---|---|---|
| `assets/models/quaternius-nature` | Stylized Nature MegaKit (무료 Standard 버전, 68개 모델: 나무, 덤불, 풀, 꽃, 돌, 버섯 등). glTF 형식만 넣음 | Quaternius, https://quaternius.com/packs/stylizednaturemegakit.html | CC0 1.0 |
| `assets/models/quaternius-village` | Medieval Village MegaKit (무료 Standard 버전, 176개 조각: 벽, 모서리, 지붕, 박공, 문, 창, 소품). glTF 형식만 넣음. 마을 건물은 이 조각을 코드(`python/rendering/village.py`)로 조립 | Quaternius, https://quaternius.com/packs/medievalvillagemegakit.html | CC0 1.0 |
| `assets/models/scarecrow/scarecrow_typeB.glb` | 허수아비 ★ | Poly Pizza, "Scarecrow" by Poly by Google (2017), https://poly.pizza/m/7qFs_DjjuVp | CC-BY (Creative Commons Attribution): 작가 표기 필요 |
| `assets/models/scarecrow/scarecrow_typeA.glb` | 허수아비 ★★ (모델 내부 이름 "100Avatars_112_BanHammerDude") | Poly Pizza, "Ban Hammer Dude" by Polygonal Mind (100 Avatars R2, 2023), https://poly.pizza/m/8dfdidvGp3 | CC0 (Public Domain) |
| `assets/models/scarecrow/scarecrow_typeC.glb` | 허수아비 ★★★ | Poly Pizza, "skeleton" by Anonymous (2021), https://poly.pizza/m/is93VOAvsf | CC-BY (Creative Commons Attribution): 작가 표기 필요(작가 이름 비공개: Anonymous) |
| `assets/models/sparrow/sparrow.glb` | 참새 (타임랩스 참새 떼, 막힌 참새). 애니메이션이 없어서 날갯짓·쪼기는 코드로 만듦(rendering/critters.py) | Poly Pizza, "Sparrow" by Poly by Google (2017), https://poly.pizza/m/eVTHotZ9Bc_ | CC-BY (Creative Commons Attribution): 작가 표기 필요 |
| `assets/ui/elv-inventory` | Free Inventory for Farming RPG: 인벤토리 판넬, 칸, 선택 표시, 핫바 막대 (픽셀 아트 PNG) | ElvGames, https://elvgames.itch.io/free-inventory-for-rpg-or-farming-games ("Artwork created by ElvGames") | 개인·상업 사용과 수정 허용, 출처 표기 권장, 판매·자기 것이라 주장 금지 (License.txt) |
| `assets/models/tools/sickle.glb` | 낫 (손에 들 때) | Poly Pizza, CreativeTrio https://poly.pizza/u/CreativeTrio | CC0 |
| `assets/models/tools/Hoe.glb` | 괭이 (손에 들 때) | Poly Pizza, CreativeTrio https://poly.pizza/u/CreativeTrio | CC0 |
| `assets/models/tools/pickaxe.glb` | 곡괭이 (손에 들 때) | Poly Pizza, Pichuliru https://poly.pizza/u/Pichuliru | CC0 |
| `assets/models/tools/watering_can.glb` | 물뿌리개 (손에 들 때). 받은 OBJ를 GLB로 바꿈(tools/obj2glb.py, 원본 OBJ는 _잡동사니/watering_can_obj) | Poly Pizza, "Water Can" by Zoe XR (2020), https://poly.pizza/m/7EfDXOcziyF | CC-BY (Creative Commons Attribution): 작가 표기 필요 |
| `assets/ui/icons/MV Icons Farm Tools/Individual Icons/pickaxe.png` (원본 512 px), `pickaxe-32.png` (32 px로 줄이고 외곽선을 더한 인벤토리 아이콘) | 곡괭이 아이콘. Caz Wolf 팩이 아니라 폴더만 같이 씀 | Flaticon, "곡괭이" by DinosoftLabs (Dinosoft Flat, Construction 패키지), https://www.flaticon.com/authors/dinosoftlabs | Flaticon 라이선스: 저작자 표시를 하면 개인·상업 무료 ("Pickaxe icon by DinosoftLabs - Flaticon") |
| `assets/models/quaternius-city/` | 마을 도로: Street_2Lane(인도 포함 2차선), Street_Asphalt_6x6·Sidewalk_Corner_Round_3m(2차선 사거리를 조합), Decal_Crosswalk(횡단보도)와 기본색 텍스처 3장. tools/lay_village_roads.py로 배치(0.75배) | Quaternius, Downtown City MegaKit (무료판), https://quaternius.com | CC0 |
| `assets/models/tools/fishing_rod.glb` | 낚싯대 (손에 들 때). 상자 몇 개로 직접 만든 모델(_잡동사니/fishing_rod_obj -> tools/obj2glb.py) | 직접 제작 | - |
| `assets/ui/icons/models/*.png` | 울타리·울타리 문·허수아비·물고기 아이콘은 tools/make_icons.py가 위 모델(Kenney, Poly Pizza)에서 그림, 지지대(stake.png)와 스프링클러(sprinkler.png)는 코드로 만든 메시(rendering/paddy.py)에서 그림 | 직접 제작(울타리·허수아비·물고기는 원본 모델의 라이선스를 따름) | - |
| `assets/models/busstop/busStop.glb` | 버스 정류장 (농장·마을 정류장, 둥근 지붕 + 벤치) | Poly Pizza, "Bus Stop" by Zsky (2021), https://poly.pizza/u/Zsky | CC-BY (Creative Commons Attribution): 작가 표기 필요 |
| `assets/models/busstop/stop_sign.glb` | STOP 표지판 (정류장 옆) | Poly Pizza, "Stop sign" by Poly by Google (2017), https://poly.pizza/m/60GyU9CdZ9r | CC-BY (Creative Commons Attribution): 작가 표기 필요 |
| `assets/ui/icons` | Pixel Fantasy RPG Icons - Farm Tools (32 px 픽셀 아이콘: 씨앗 봉투, 괭이, 물뿌리개, 낫, 낚싯대, 날씨·계절). 지금 쓰는 것: 낫(farm-tool1), 괭이(farm-tool3), 볍씨(farm-seeds1), 농약(farm-seeds55) | Caz Wolf, https://cazwolf.itch.io/caz-pixel-farmtools (EULA: 팩의 `EULA - READ ME.txt` 링크) | 게임에 포함·재배포 허용(사용자가 EULA 확인) |
| `assets/fonts/Jua-Regular.ttf` | 주아(Jua) 한글 글꼴: HUD, 대화창, 인벤토리 글자 | Woowahan Brothers, Google Fonts https://fonts.google.com/specimen/Jua | SIL Open Font License 1.1 (`assets/fonts/OFL.txt`) |

- 같은 팩의 FBX, OBJ 등 다른 형식은 `_잡동사니/`에 보관하고 저장소에는 올리지 않음
