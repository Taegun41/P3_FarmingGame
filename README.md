# 빚내서 귀농 (Project 3)

컴퓨터그래픽스 Project 3 개인 작품. 202255554

빚을 내 할아버지의 시골집으로 귀농한 플레이어가, 직접 뛰어다니며 논을 일구고, 잠든 사이 한 달이 흐르는 동안
**그늘·물·병충해·폭우·참새·멧돼지**의 결과로 벼가 자라는 모습을 보는 3D 농사 게임입니다.
벼는 Project 2에서 만든 벼 L-시스템을 3D로 확장했고, 칸마다의 일조량은 그림자 맵으로 직접 측정합니다.

- **트랙: Python + PyOpenGL** (Starter Pack의 `python/` 위에 만듦)
- 첫 커밋 `2661152`는 Starter Pack 원본 그대로이고, 그 뒤의 커밋이 모두 이 프로젝트의 작업입니다 (`git log --reverse`)

## 1. 실행

```bash
cd python
uv sync          # 처음 한 번: pygame-ce, PyOpenGL, numpy 설치
uv run main.py   # 게임 (farm.json = Starter Pack 마을 + 농장)
```

| 환경 변수 | 뜻 |
|---|---|
| `CG_SCENE=scene.json` | Starter Pack 원래 마을만 실행 |
| `CG_INTRO=0` | 오프닝(버스 도착, 대출 고르기) 건너뛰기, 대출은 `CG_LOAN=A/B/C` |
| `CG_ALL_ITEMS=1` | 시험용: 가게 물건을 전부 들고, 차도 가진 채로 시작 |
| `CG_EVENTS=all` | 시험용: 폭우·병충해·참새가 매달 옴 |

PowerShell에서는 `$env:CG_INTRO="0"; uv run main.py`처럼 씁니다.

## 2. 조작

| 입력 | 동작 |
|---|---|
| W A S D / Shift | 이동 / 달리기 |
| 마우스 왼쪽 클릭 | 손에 든 도구로 마우스 아래 칸 작업, 울타리·허수아비 세우기 (4.5 m 안), 그 밖에는 그곳으로 걷기 |
| 마우스 오른쪽 클릭 | 가리킨 울타리·허수아비 뽑기 (무엇을 들고 있든) |
| E | 상호작용: 도구 사용, 말 걸기, 버스·차 타기, 잠자기(집 문 앞), 낚싯대 던지기 |
| 1~4, 휠 | 핫바 도구 고르기 (가방에서 클릭·드래그로 핫바에 올림) |
| I | 가방 |
| T | 차를 탄 채로 마을 ↔ 농장 이동 |
| Space | 대화 넘기기, 낚시 미니게임 감기, 한 달 넘기기 8배 빨리 감기 |
| 마우스 왼쪽 드래그 / Ctrl + 휠 | 카메라 돌리기 / 확대 |
| Esc | 열린 창 닫기, 없으면 메뉴(계속하기, 소리, 종료). 메뉴 동안 게임 멈춤 |
| M | 소리 끄기 |
| F2 F3 F4 F5 F6 F10 F12 | 디버그 표시, 컬링, 픽셀 후처리, 툰 셰이딩, 칸별 일조량, 농장 배칭, 스크린샷 |
| F7 F8 F9 | 시험용: 한 달 넘기기, 칸 일조량 바꾸기, 시계 6시로 |

## 3. 게임 흐름

1. **오프닝**: 버스로 도착해 대출(이자율 = 난이도)을 고릅니다. 이장님이 맞아 주고, 무엇이든 물어볼 수 있습니다
2. **준비 (6시 ~ 22시)**: 마을 상점에서 도구·볍씨·농약·지지대·허수아비·울타리를 사고, 논에서 풀 베기 → 돌 깨기 → 땅 갈기 → 모심기 → 물 주기.
   일을 하면 시간이 흐르고(저녁엔 더뎌짐), 해가 움직여 하늘·그림자가 바뀝니다
3. **잠자기**: 집 문 앞에서 E. 하늘 시점으로 한 달(1일 ~ 30일)이 흐르며 날짜에 맞춰 폭우, 병충해, 참새 떼, 멧돼지가 찾아옵니다
4. **결산**: 깨어나면 양피지에 그달 결과(잘 자람, 물 부족·과다, 피해, 이자)와 한줄 평
5. 다 익은 벼를 베어 농협에 팔고 은행에서 빚을 갚습니다. 땅을 사서 넓히고, 낚시로 부수입, 돈을 모아 박씨의 중고차를 살 수 있습니다

## 4. 이 프로젝트에서 한 것 (Starter Pack과 구분)

**Starter Pack이 준 것**: 마을 장면, 캐릭터·강아지·공, glTF 로더와 스키닝, Blinn-Phong + 그림자 맵 렌더러, 충돌, 마우스 선택, 미니맵, 효과음

**직접 만든 것**

| 분야 | 내용 | 주요 파일 |
|---|---|---|
| 일조량 측정 (핵심 CG) | 하루 해 위치 여러 개로 논만의 깊이 패스를 그려 칸마다 빛 받은 비율을 계산, 벼 성장에 반영 (F6로 보기) | `rendering/sunlight.py` |
| 벼 L-시스템 3D | P2 벼 문법 계승. 확률 규칙(병충해 L→l, 폭우 P→X, 참새·멧돼지 P→E, 물 부족 시듦), 3D 굴성 터틀로 줄기·잎·낟알 메시, 계산 9포기 / 보이는 16포기 복사 | `logic/lsystem.py`, `rendering/plant_mesh.py` |
| 셰이더 | 하늘(전체 화면 삼각형, 구름 fbm, 해·달·별, 시간대 색), 물(사인파 정점 변위, Fresnel, 알파 블렌딩), 툰 셰이딩, 픽셀 후처리 | `renderer.py`, `rendering/sky.py`, `rendering/pixelate.py` |
| 절차적 메시 | 논(물 상태별 마른 땅·물 댄 논·넘친 논), 호수, 로우폴리 산(플랫 셰이딩, 계절 텍스처), 지지대, 숲 벽 | `rendering/paddy.py`, `water.py`, `mountains.py`, `batch.py` |
| 가시성·최적화 (W10) | 뒷면 제거, 시야 절두체 컬링(p-꼭짓점), 칸 4x4 덩어리 정적 배칭, 정적 AABB 캐시, 작은 풀 그림자 제외 | `rendering/culling.py`, `farm_view.py`, `batch.py` |
| 게임 로직 | 칸 상태 기계, 물 상태, 울타리(BFS로 안쪽 판정), 허수아비 범위, 시간·피로, 경제·대출·상점, 낚시 미니게임, 월 결산 | `logic/*.py` |
| UI·연출 | HUD(시계 반원, 상태창), 핫바·가방, 상점, 땅 지도, 이장님 대화, ESC 메뉴, 시간 감기, 작업 애니메이션, 타임랩스 | `main.py`, `rendering/hud.py` |
| 장면 | 농장 구역, 버스 이동, 마을 도로 재배치, NPC 상점, 강·호수, 숲 띠, 산줄기 | `farm.json`, `village.json`, `tools/` |

규칙(`logic/`)은 OpenGL과 pygame을 모르고, 화면(`rendering/`, `main.py`)이 그 상태를 읽어 그립니다. 수치는 `python/data/*.json`에 있습니다.

## 5. Project 2 계승

벼 생장 모델은 Project 2(2D 벼 농사 데모, JavaScript)의 벼 L-시스템을 계승해 3D로 확장했습니다.
기호 체계와 계절별 규칙(`grammar.js`), 굴성 터틀(`draw.js`), 수치(`config.js`)를 Python으로 옮겼고,
P2에서 쓴 `nylki/lindenmayer`(MIT) 라이브러리 대신 문자열 다시쓰기를 직접 구현했습니다. P2의 비옥도 자리에 일조량이 들어갑니다.

## 6. 출처

모든 에셋의 출처와 라이선스는 `ASSETS.md`에 있습니다. 출처 표기가 필요한(CC-BY 등) 에셋:

- "Water Can" by Zoe XR, "Bus Stop" by Zsky, "Stop sign" by Poly by Google, "Scarecrow" by Poly by Google, "skeleton" by Anonymous: Poly Pizza, CC-BY
- "Pickaxe icon by DinosoftLabs - Flaticon"
- Free Inventory for Farming RPG: Artwork created by ElvGames
- Pixel Fantasy RPG Icons - Farm Tools: Caz Wolf
- 주아(Jua) 글꼴: Woowahan Brothers, SIL OFL 1.1

## 7. AI 사용

계획, 코드 작성, 디버깅, 커밋 메시지, 문서 초안에 Claude(Anthropic)를 사용했습니다.
무엇을 만들지, 범위와 우선순위, 디자인 판단, 화면 확인과 커밋 승인은 직접 했습니다. 자세한 내용은 보고서에 적었습니다.
