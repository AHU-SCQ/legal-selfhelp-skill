# 娉曞緥鑷姪鍔╂墜 路 Web 鐗?
鎶?`legal-selfhelp` skill(v2.0.1)鍙樻垚鍙儴缃茬殑缃戠珯:FastAPI 鍚庣 + 绉诲姩绔亰澶╃晫闈€?瀹屽叏澶嶇敤 skill 鏈綋鐨?SKILL.md 鎸囦护涓庣绾挎硶鏉″簱(`lookup_statute.py` 鐨?bigram+IDF 妫€绱?,
姣忔鎻愰棶鍏堣嚜鍔ㄩ妫€绱㈡硶鏉℃敞鍏ョ郴缁熸彁绀?鍐嶆祦寮忚皟鐢?LLM 浣滅瓟銆?
## 浣撻獙澧炲己(鐩稿 skill 鏈綋,涓嶆敼鍔?skill 鏂囦欢)
- **鍙ｈ鈫掓硶瑷€娉曡鍏抽敭璇嶆墿鍏?*:妫€绱㈠墠鑷姩鎶?鍊熼挶涓嶈繕/涔板埌鍋囪揣/鎴夸笢涓嶉€€鎶奸噾"绛夊ぇ鐧借瘽
  鏄犲皠涓?鍊熸鍚堝悓/娆鸿瘓路娑堣垂鑰?绉熻祦鍚堝悓"绛夋硶寰嬫帾杈炲苟鍏ユ煡璇?鍙洖璐ㄩ噺澶у箙鎻愬崌
  (绀轰緥:闂?鍊熼挶涓嶈繕"鍛戒腑銆婃皯娉曞吀銆嬬 667/668/680 鏉?"涔板埌鍋囪揣"鍛戒腑銆婃秷璐硅€呮潈鐩婁繚鎶ゆ硶銆嬬 55 鏉?銆?- **鍋滄鐢熸垚**:娴佸紡杈撳嚭涓寜閽彉涓?鍋滄",鍙殢鏃朵腑鏂苟淇濈暀宸茬敓鎴愰儴鍒嗐€?- **澶嶅埗鎸夐挳**:姣忔潯鍔╂墜鍥炲鍙竴閿鍒?渚夸簬甯﹁蛋璧疯瘔鐘惰崏绋跨瓑)銆?- **琛ㄦ牸娓叉煋**:鍥炲涓殑 Markdown 琛ㄦ牸浼氭覆鏌撲负鐪熻〃鏍笺€?
## 鐩綍缁撴瀯
```
legal-selfhelp-web/
鈹溾攢鈹€ app/
鈹?  鈹溾攢鈹€ config.py      # 鐜鍙橀噺 + .env 瑙ｆ瀽,skill 鏍圭洰褰曞畾浣?鈹?  鈹溾攢鈹€ skill.py       # 璇诲彇 SKILL.md 鏋勫缓绯荤粺鎻愮ず
鈹?  鈹溾攢鈹€ statute.py     # 澶嶇敤 skill 鐨?StatuteIndex + 鍙ｈ鍏抽敭璇嶆墿鍏?鈹?  鈹溾攢鈹€ llm.py         # OpenAI 鍏煎娴佸紡瀹㈡埛绔?+ mock 妯″紡
鈹?  鈹溾攢鈹€ chat.py        # 娑堟伅缁勮(绯荤粺鎻愮ず + 娉曟潯娉ㄥ叆 + 鍘嗗彶)
鈹?  鈹斺攢鈹€ main.py        # FastAPI 鍏ュ彛:/api/chat(SSE)銆?api/statute銆?api/health
鈹溾攢鈹€ web/               # 绉诲姩绔亰澶╃晫闈?绾?HTML/CSS/JS,鏃犳瀯寤烘楠?
鈹溾攢鈹€ selftest.py        # 绂荤嚎鑷:楠岃瘉娉曟潯绱㈠紩涓庢绱?鈹溾攢鈹€ .env.example       # 閰嶇疆妯℃澘
鈹溾攢鈹€ requirements.txt
鈹溾攢鈹€ Dockerfile
鈹斺攢鈹€ README.md
```

## 鏈湴杩愯
```powershell
cd legal-selfhelp-web
Copy-Item .env.example .env   # 鐒跺悗缂栬緫 .env 濉叆 LLM_API_KEY
python -m uvicorn app.main:app --host 0.0.0.0 --port 8000
```
娴忚鍣ㄦ墦寮€ http://localhost:8000(鎵嬫満鍚屼竴灞€鍩熺綉鍙敤鐢佃剳 IP 璁块棶)銆?
娌℃湁 API Key 鎯冲厛鐪嬬晫闈?鎶?`.env` 閲屾敼鎴?`LLM_PROVIDER=mock`,鍚姩鍚庢槸妯℃嫙娴佸紡杈撳嚭銆?
## 閰嶇疆
| 鍙橀噺 | 榛樿 | 璇存槑 |
|---|---|---|
| LLM_API_KEY | 绌?| DeepSeek 骞冲彴鑾峰彇 |
| LLM_PROVIDER | deepseek | 濉?mock 鍙棤 Key 浣撻獙 |
| LLM_BASE_URL | https://api.deepseek.com/v1 | 鍏煎浠绘剰 OpenAI 椋庢牸绔偣 |
| LLM_MODEL | deepseek-chat | 鍙崲 deepseek-reasoner 绛?|
| LLM_TEMPERATURE | 0.3 | 瓒婁綆瓒婁弗璋?|
| STATUTE_TOP_K | 18 | 姣忔娉ㄥ叆鐨勬硶鏉℃潯鏁?|
| STATUTE_EXPAND | 1 | 鍙ｈ鍏抽敭璇嶆墿鍏呭紑鍏?1 寮€ / 0 鍏? |
| MAX_HISTORY_MESSAGES | 24 | 淇濈暀鐨勫巻鍙叉秷鎭暟 |
| SKILL_ROOT | 鑷姩 | 鎸囧悜鍚?SKILL.md 涓?references/ 鐨勭洰褰?|

鎹㈠浗鍐呮ā鍨嬪彧闇€鏀逛笁涓彉閲?绀轰緥瑙?`.env.example`):閫氫箟 qwen-plus銆佹櫤璋?glm-4-flash銆丱penAI gpt-4o-mini 鍧囧彲銆?
## 鑷
```powershell
python selftest.py    # 鎵撳嵃绱㈠紩鏉℃暟(绾?2000 鏉?涓庡悇鍦烘櫙妫€绱㈠懡涓?```

## Docker 閮ㄧ讲
鏋勫缓涓婁笅鏂囨槸**宸ヤ綔鍖烘牴鐩綍**(鍚?`legal-selfhelp-repo`):
```powershell
cd <skill 仓库根目录>
docker build -f legal-selfhelp-web/Dockerfile -t legal-selfhelp-web .
docker run -d --name legal-selfhelp -p 8000:8000 -e LLM_API_KEY=sk-xxx legal-selfhelp-web
```

## 涓婄嚎姝ラ(绠€瑕?
1. 浜戞湇鍔″櫒(鍥藉唴闇€ ICP 澶囨,娴峰鍏嶅妗堝彲褰撳ぉ涓婄嚎)銆?2. 鍩熷悕瑙ｆ瀽鍒版湇鍔″櫒 IP,閰?HTTPS(濡?Caddy / Nginx + Let's Encrypt 鍏嶈垂璇佷功)銆?3. 鐢?Docker 鍚姩鏈嶅姟,鍙嶅悜浠ｇ悊 443 鈫?8000銆?4. 闈㈠悜鍏紬鐨勭敓鎴愬紡 AI 鏈嶅姟,鎸夈€婄敓鎴愬紡浜哄伐鏅鸿兘鏈嶅姟绠＄悊鏆傝鍔炴硶銆嬪畬鎴愮櫥璁?澶囨,椤甸潰淇濈暀鍏嶈矗澹版槑銆?
## 鍏嶈矗澹版槑
鏈伐鍏锋彁渚涙硶寰嬪父璇嗐€佺▼搴忔寚寮曚笌鏂囦功鑽夌,涓嶆瀯鎴愭墽涓氬緥甯堝嚭鍏风殑娉曞緥鎰忚;娑夊強澶ч銆佷汉韬嚜鐢便€佸垜浜嬮闄╃瓑浜嬮」,璇峰湪鍏抽敭鑺傜偣鍜ㄨ鎵т笟寰嬪笀銆