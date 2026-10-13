import json
import re
from textwrap import dedent
from openai_chat import chat_req,AsyncOpenAI
from create_image_world import create_image
import requests
import time
import os
from local_llm import local_completion

#---------------- OpenAI API -----------------
a_client =AsyncOpenAI(
    base_url=os.getenv("LLM_API_URL", "http://127.0.0.1:64650/v1"),
    api_key=os.getenv("LLM_API_KEY", "local-not-required"),
    max_retries=0,
    timeout=float(os.getenv("LLM_REQUEST_TIMEOUT", "120")),
    )

sdxl_url = os.getenv("IMAGE_API_URL", "http://127.0.0.1:64656")

# YuE2 REST API
YUE2_API_BASE_URL = os.getenv("YUE2_API_URL", "http://127.0.0.1:8002").rstrip("/")
YUE2_RELEASE_ENDPOINT = f"{YUE2_API_BASE_URL}/release_task"
YUE2_PLAN_ENDPOINT = f"{YUE2_API_BASE_URL}/plan"
YUE2_EDIT_ENDPOINT = f"{YUE2_API_BASE_URL}/edit_task"
YUE2_REGENERATE_ENDPOINT = f"{YUE2_API_BASE_URL}/regenerate_task"
YUE2_QUERY_ENDPOINT = f"{YUE2_API_BASE_URL}/query_result"
YUE2_HEALTH_ENDPOINT = f"{YUE2_API_BASE_URL}/health"

# ポーリング設定: 2秒間隔・タイムアウト15分
YUE2_POLL_INTERVAL = 2
YUE2_POLL_TIMEOUT = 900


DEFAULT_SYSTEM_ROLE = "あなたは賢いAIです。userの要求や質問に正しく答えること"
JSON_SYSTEM_ROLE = (
    "あなたはJSON生成APIです。指定されたスキーマのJSONオブジェクトだけを返してください。"
    "承諾、前置き、説明、Markdownは出力しないでください。"
)


async def llm(user_msg, music_backend="remote", system_role=None):
    print("LLM")
    if music_backend == "local_cpp":
        return {"message": await local_completion(user_msg)}
    response_json = await chat_req(
        a_client, user_msg, system_role or DEFAULT_SYSTEM_ROLE
    )
    return {"message": response_json}


def _extract_json(text):
    """LLM返答からJSONオブジェクトを抽出する。"""
    if not text:
        raise ValueError("LLMの返答が空です")
    fenced = re.search(r"```(?:json)?\s*([\s\S]*?)\s*```", text, re.IGNORECASE)
    candidate = fenced.group(1).strip() if fenced else text.strip()
    try:
        value = json.loads(candidate)
    except json.JSONDecodeError:
        # 解説が前後に付いた場合は最初のJSONオブジェクを探す。
        start = candidate.find("{")
        if start < 0:
            raise
        value, _ = json.JSONDecoder().raw_decode(candidate[start:])
    if not isinstance(value, dict):
        raise ValueError("LLMの返答がJSONオブジェクトではありません")
    return value


async def llm_json(prompt, music_backend="remote"):
    """JSONを要求し、壊れた返答はLLMに一度だけ修復させる。"""
    response = await llm(prompt, music_backend, JSON_SYSTEM_ROLE)
    text = response["message"]
    try:
        return _extract_json(text)
    except (json.JSONDecodeError, ValueError) as error:
        print(f"JSONのパースに失敗。修復を試行します: {error}")
        repair_prompt = dedent(f"""
            以下の壊れたJSONを正しいJSONオブジェクトに修復してください。
            内容は変更せず、JSON以外の解説やMarkdownは出力しないでください。
            {text}
        """).strip()
        repaired = await llm(repair_prompt, music_backend, JSON_SYSTEM_ROLE)
        return _extract_json(repaired["message"])


def _normalize_lyrics_sections(value):
    """LLMの歌詞をGUI/YuE2共通のセクション辞書にする。"""
    if isinstance(value, dict):
        sections = {}
        for key, text in value.items():
            if text is None:
                continue
            if isinstance(text, list):
                sections[str(key)] = "\n".join(str(line).strip() for line in text if str(line).strip())
            else:
                sections[str(key)] = str(text)
        return sections
    if isinstance(value, list):
        sections = {}
        for item in value:
            nested = _normalize_lyrics_sections(item)
            sections.update(nested)
        return sections
    if not isinstance(value, str) or not value.strip():
        return {}

    text = value.strip()
    try:
        return _normalize_lyrics_sections(json.loads(text))
    except (json.JSONDecodeError, TypeError):
        pass

    # Gemmaが返すことのある `[[ "verse": "..." ]]` を救済する。
    if text.startswith("[[") and text.endswith("]]" ):
        try:
            return _normalize_lyrics_sections(json.loads("{" + text[2:-2].strip() + "}"))
        except json.JSONDecodeError:
            pass
    return {"verse": text}


def _lyrics_line_count(sections):
    return sum(
        1
        for text in sections.values()
        for line in str(text).splitlines()
        if line.strip()
    )


def _validate_generated_song(song, *, min_lyrics_lines=16):
    """Reject valid JSON that contains an acknowledgement instead of a song."""
    if not isinstance(song, dict):
        raise ValueError("作詞結果がJSONオブジェクトではありません")

    title = str(song.get("title") or "").strip()
    if not title:
        raise ValueError("曲名が空です")
    if re.search(r"承知(?:いた)?しました|了解しました|かしこまりました", title):
        raise ValueError("曲名の代わりに応答文が返されました")

    sections = _normalize_lyrics_sections(song.get("lyrics"))
    section_names = {
        re.sub(r"[\s_-]*\d+$", "", str(name).strip().lower())
        for name in sections
    }
    required = {"verse", "chorus", "bridge", "outro"}
    missing = required - section_names
    if missing:
        raise ValueError(f"歌詞の必須セクションがありません: {', '.join(sorted(missing))}")

    line_count = _lyrics_line_count(sections)
    if line_count < min_lyrics_lines:
        raise ValueError(f"歌詞が短すぎます: {line_count}行")

    combined = "\n".join([title, *(str(value) for value in sections.values())])
    instruction_markers = (
        r"JSONデータ", r"jsonData", r"ユーザーの(?:作曲の)?意図", r"指定された形式",
        r"\btitle\b", r"\blyrics\b", r"\bgenre\b", r"\btheme\b", r"\batmosphere\b",
    )
    marker_count = sum(
        bool(re.search(pattern, combined, re.IGNORECASE))
        for pattern in instruction_markers
    )
    if marker_count >= 2:
        raise ValueError("歌詞の代わりにプロンプトの説明文が返されました")

    genre = str(song.get("genre") or song.get("caption") or "").strip()
    if not genre:
        raise ValueError("音楽スタイルが空です")

    song["title"] = title
    song["lyrics"] = sections
    song["genre"] = genre
    return song


def _compact_genre_tags(genre_tags):
    """Keep the local prompt small while giving Gemma useful style vocabulary."""
    limits = {"genre": 80, "instrument": 60, "mood": 50, "gender": 20, "timbre": 30}
    compact = {}
    for key, limit in limits.items():
        values = genre_tags.get(key, [])
        compact[key] = list(dict.fromkeys(str(value) for value in values))[:limit]
    return compact


def _parse_tagged_lyrics(lyrics):
    """[Verse]/[Chorus]タグ付き歌詞テキストを、表示用の順序付き辞書へ変換する。"""
    sections = {}
    current = None
    counts = {}
    for raw_line in str(lyrics or "").splitlines():
        line = raw_line.strip()
        match = re.fullmatch(r"\[([^\]]+)\]", line)
        if match:
            base = match.group(1).strip()
            counts[base] = counts.get(base, 0) + 1
            current = base if counts[base] == 1 else f"{base} {counts[base]}"
            sections[current] = ""
        elif current and line:
            sections[current] += ("\n" if sections[current] else "") + line
    return sections


def build_music_description(song):
    """生成済みメタデータからUI・画像生成用の短い曲解説を作る。"""
    title = str(song.get("title") or "この曲").strip()
    theme = str(song.get("theme") or "歌詞の世界").strip()
    atmosphere = str(song.get("atmosphere") or "印象的").strip()
    genre = str(song.get("caption") or song.get("genre") or "音楽スタイル").strip()
    message = (
        f"「{title}」は、{theme}をテーマに、{atmosphere}という雰囲気を持つ楽曲です。"
        f"{genre}を基調に、歌詞の情景と感情が自然に伝わる構成になっています。"
    )
    return {"message": message}


def _tagged_vocal_line_count(lyrics):
    instrumental = {"intro", "outro", "instrumental", "inst"}
    return sum(
        len([line for line in text.splitlines() if line.strip()])
        for name, text in _parse_tagged_lyrics(lyrics).items()
        if re.sub(r"\s+\d+$", "", name).lower() not in instrumental
    )


async def _local_e4b_legacy_music_generation(user_input, genre_tags, previouse_title):
    """従来の固定16行・セクション辞書方式を互換用に維持する。"""
    song_prompt = dedent(f"""
        あなたは日本語の作詞家であり、AI作曲用の音楽ディレクターです。
        ユーザーの依頼から一曲分のデータを作成し、JSONオブジェクトだけを返してください。
        Markdown、コードフェンス、前置き、説明文は禁止です。

        必須JSON構造:
        {{
          "title": "日本語の曲名",
          "lyrics": {{
            "verse": ["一行目", "二行目", "三行目", "四行目"],
            "chorus": ["一行目", "二行目", "三行目", "四行目"],
            "bridge": ["一行目", "二行目", "三行目", "四行目"],
            "outro": ["一行目", "二行目", "三行目", "四行目"]
          }},
          "genre": "スタイル記述用の英語タグをカンマ区切り",
          "theme": "日本語の主題",
          "atmosphere": "日本語の雰囲気"
        }}

        作詞規則:
        - verse、chorus、bridge、outroを各4行、全体で必ず16行にする。
        - 各行は情景または感情が伝わる自然な一文にする。
        - 歌詞は日本語だけ、genreだけ英語にする。
        - ユーザー指定のタイトル、歌詞、ジャンル、楽器を優先する。
        - おまかせの場合は前回と異なる題材、語彙、曲調を選ぶ。
        - インストゥルメンタル指定時は各行を括弧で囲んだ演奏・展開指示にする。
        - genreにはジャンル、楽器、ムード、ボーカル特性を簡潔に含める。

        使用可能なスタイルタグの参考:
        {json.dumps(_compact_genre_tags(genre_tags), ensure_ascii=False)}

        前回のタイトル: {previouse_title or "なし"}
        ユーザーの依頼: {user_input}
    """).strip()
    song = await llm_json(song_prompt, "local_cpp")
    song["lyrics"] = _normalize_lyrics_sections(song.get("lyrics"))
    required = {"verse", "chorus", "bridge", "outro"}
    if not required.issubset(song["lyrics"]) or _lyrics_line_count(song["lyrics"]) < 16:
        correction_prompt = dedent(f"""
            次のJSONを修正し、JSONオブジェクトだけを返してください。
            lyricsにはverse、chorus、bridge、outroを必ず含め、各値を4個の日本語歌詞からなる配列にしてください。
            全体は必ず16行です。title、genre、theme、atmosphereは維持してください。
            JSON: {json.dumps(song, ensure_ascii=False)}
        """).strip()
        song = await llm_json(correction_prompt, "local_cpp")
        song["lyrics"] = _normalize_lyrics_sections(song.get("lyrics"))
    if not required.issubset(song["lyrics"]) or _lyrics_line_count(song["lyrics"]) < 16:
        raise ValueError("Gemma 4 E4Bが16行の必須歌詞構造を返しませんでした")
    return True, song, build_music_description(song), ""


async def _local_e4b_music_generation(
    user_input, genre_tags, previouse_title, vocal_language="ja", no_vocal=False,
):
    """Gemma 4 E4BからYuE2用の [Verse]/[Chorus] タグ付き歌詞とスタイル記述を作る。"""
    language_names = {"ja": "日本語", "en": "英語", "zh": "中国語", "ko": "韓国語"}
    language = language_names.get(vocal_language, "日本語")
    target_lines = 16
    song_prompt = dedent(f"""
        あなたは作詞家であり、AI作曲モデルYuE2用の音楽ディレクターです。
        ユーザーの依頼から一曲分のデータを作成し、JSONオブジェクトだけを返してください。
        Markdown、コードフェンス、前置き、説明文は禁止です。

        必須JSON構造:
        {{
          "title": "曲名",
          "lyrics": "[Verse]\\n歌詞...\\n\\n[Chorus]\\n歌詞...\\n\\n[Outro]",
          "caption": "YuE2向けの自然な英語スタイル記述",
          "theme": "日本語の主題",
          "atmosphere": "日本語の雰囲気"
        }}

        作詞規則:
        - 歌詞は{language}のみ。翻訳、ローマ字併記、説明文は禁止。
        - 歌唱部は[Verse]、[Pre-Chorus]、[Chorus]、[Bridge]を使う。
        - [Intro]、[Outro]、[Instrumental]、ソロ系タグの直下には歌詞を書かない。
        - 約{target_lines}行以上を目安に、複数のVerseと反復Chorusで一曲分の展開を作る。
        - 指定された歌詞は文言を変えず、セクションへ配置する。
        - captionは30～60語の自然な英語1文。ジャンル/時代、ムード、ボーカル特性を含める。
        - captionで角括弧タグや単なるカンマ区切りキーワード列を使わない。
        - インストゥルメンタル指定時はlyricsを"[Instrumental]"だけにし、歌詞を書かない。

        前回のタイトル: {previouse_title or "なし"}
        ボーカルなし: {"はい" if no_vocal else "いいえ"}
        ユーザーの依頼: {user_input}
    """).strip()

    song = await llm_json(song_prompt, "local_cpp")
    tagged_lyrics = str(song.get("lyrics", "")).strip()
    valid = no_vocal or (
        "[Verse" in tagged_lyrics and "[Chorus" in tagged_lyrics
        and _tagged_vocal_line_count(tagged_lyrics) >= max(8, target_lines - 4)
    )
    if not valid:
        correction_prompt = dedent(f"""
            次のJSONのlyricsだけを[Verse]/[Chorus]タグ付き形式へ修正し、JSONだけを返してください。
            [Verse]と[Chorus]を含め、{language}だけで{target_lines}行以上にしてください。
            [Intro]と[Outro]の直下には歌詞を書かないでください。caption等は維持してください。
            JSON: {json.dumps(song, ensure_ascii=False)}
        """).strip()
        song = await llm_json(correction_prompt, "local_cpp")
        tagged_lyrics = str(song.get("lyrics", "")).strip()
    if not no_vocal and ("[Verse" not in tagged_lyrics or "[Chorus" not in tagged_lyrics):
        raise ValueError("Gemma 4 E4Bがタグ付き歌詞構造を返しませんでした")

    song["yue2_lyrics"] = "[Instrumental]" if no_vocal else tagged_lyrics
    song["lyrics"] = ({"Instrumental": ""} if no_vocal else _parse_tagged_lyrics(tagged_lyrics))
    song["genre"] = str(song.get("caption") or song.get("genre") or "").strip()

    return True, song, build_music_description(song), ""


async def music_generation(
    user_input, genre_tags, previouse_title, music_backend="remote",
    vocal_language="ja", no_vocal=False, lyrics_format="yue2",
):
    print("=====>>>>>user_input=",user_input)
    if music_backend == "local_cpp":
        if lyrics_format == "legacy":
            return await _local_e4b_legacy_music_generation(
                user_input, genre_tags, previouse_title
            )
        return await _local_e4b_music_generation(
            user_input, genre_tags, previouse_title, vocal_language, no_vocal,
        )
    request_song = dedent(f"""
        ユーザーの入力の意図を正確に判断して選択肢から選び、指定されたワードを返しなさい。選択肢->
        1) autoや、おまかせの場合の指定ワードは'generatSong',
        2) 歌詞を指定している場合の指定ワードは'lyrics',
        3) 曲のジャンルやテーマを入力している場合の指定ワードは'genre',
        4) 歌詞の雰囲気を入力していると判断できる場合の指定ワードは'theme',
        5) 曲のタイトルを入力していると判断できる場合の指定ワードは'title',
        検出された指定ワードは、json内に記載すること。
        user_inputにタイトル、ジャンル、ムード、楽器について記載がある場合は、各々をjesonのtitle、genre、atmosphereにinstruments記載すること。
        json形式は以下の通りとする。必ずすべてのキーを記載すること。必ずjson形式で出力すること。
        楽器が記載されている場合は、genreに追加すること。
        ただし、json形式の出力は以下のようにコードブロックで囲むこと。
        ```json
        {{"word": "指定ワード", "title": "タイトル", "lyrics": "歌詞", "genre": "ジャンル", "theme": "テーマ", "atmosphere": "歌詞の雰囲気", "instruments": "楽器"}}
        ```
        該当がない場合の指定ワードはnullです。「これで良いか聞いてください」のような確認文は使ってはいけません。
        genreには音楽ジャンル(ロック、ポップ、ジャズ、バラード等)とその形容を、themeには歌詞の主題を入れること。両者を混同しないこと。
        記入例1: 入力「疾走感のあるロック、テーマは青春」→ {{"word": "genre", "title": null, "lyrics": null, "genre": "疾走感のあるロック", "theme": "青春", "atmosphere": null, "instruments": null}}
        記入例2: 入力「夜の海辺で聴きたい切ないバラード」→ {{"word": "theme", "title": null, "lyrics": null, "genre": "バラード", "theme": "夜の海辺", "atmosphere": "切ない", "instruments": null}}
        ユーザーの入力={user_input}
    """).strip()
    print("request_song=", request_song)
    try:
        json_data = await llm_json(request_song, music_backend)
        print("抽出されたJSONデータ:", json_data)
    except (json.JSONDecodeError, ValueError) as error:
        print("JSONの修復にも失敗しました:", error)
        return await gen_lyrics(None, None, None, user_input, None, None, genre_tags, music_backend)
    sel_word = json_data.get('word', None)
    print("sel_word=", sel_word)

    # sel_wordから処理を分岐
    if sel_word == "generatSong":
        song_generate = "音楽の生成をする場合のタイトルを一つだけ提案してください。\
            タイトルは様々な場面や時間、景色、思い、人、モノ、世界など、音楽のタイトルに相応しいことを想定して多彩で変化に富む内容を考えること。\
            例えは、故郷、夕暮れ、星、思い出、愛、旅、夢、静か、夜、都会、山、海、アニメ、ロボット、AI、未来、過去、世界、日本、大阪、東京、その他の都市、など、\
            これ以外も考慮しつつ多彩なテーマからタイトルを選ぶ。音楽のジャンルや雰囲気をから考えるのも効果的です。\
            LLMの持つ特性に偏りがちなので自らの特性にこだわらないタイトルを考えること。タイトルは必ず記入すること。内容だけで説明は不要です。\
            タイトルは日本で作成して下さい。難しい漢字は使わないこと。前回とは異なる雰囲気やテーマのタイトルを考えてください。前回作成したタイトルは以下の通りです。前回作のタイトル="
        song_generate =song_generate+ previouse_title
        response = await llm(song_generate, music_backend)
        print("おまかせesponse=", response)
        return await music_generation(response["message"], genre_tags, previouse_title, music_backend)
    elif sel_word in ["lyrics", "genre", "theme", "atmosphere",'title']:
        return await gen_lyrics(
            json_data.get('title'), json_data.get('lyrics'), json_data.get('genre'),
            json_data.get('theme'), json_data.get('atmosphere'),
            json_data.get('instruments'), genre_tags, music_backend,
        )
    else:
        print("意図分類が不明なため、入力全体をテーマとして作詞します")
        return await gen_lyrics(None, None, None, user_input, None, None, genre_tags, music_backend)


#　歌詞、ジャンル、テーマ,雰囲気　から作詞と作曲をする
async def gen_lyrics(title, lyrics, genre, theme, atmosphere, instruments, genre_tags, music_backend="remote"):
    json_data = {
        "title":title,
        "lyrics": lyrics,
        "genre": genre,
        "theme": theme,
        "atmosphere": atmosphere,
        "instruments":instruments,
    }
    request_msg = dedent(f"""
        jsonDataで示されたユーザーの作曲の意図を正確に判断して作詞のための指定されたlyrics形式と作曲のためのgenreを作成しなさい。
        title、歌詞、ジャンル、ムード（雰囲気）、楽器はユーザー入力に記載があればそのまま採用すること。
        ただし、ジャンル、ムード（雰囲気）、楽器は日本語で入力された場合はそのまま採用せず、必ず英語に翻訳すること。
         "genre"については、ユーザーの入力を採用しても、追加で曲の雰囲気にある、他のタグを追加しても構いません。
        lyrics形式を作成するとき、ユーザーのリクエストの"lyrics"に歌詞があればそのまま変形せずに歌詞として使ってlyrics形式を作成すること。
        ユーザーのリクエストの"lyrics"がすでにlyrics形式の場合はそのまま採用すること。
        ユーザーのリクエストの"lyrics"に歌詞がない場合のlyrics形式は、歌詞の内容を表すものとして、曲のジャンルやテーマ、歌詞の雰囲気を考慮して作成すること。
        英語の歌詞は書いてはいけません。英単語も使ってはいけません。更に日本語以外、他のどのような言語も使わないこと。
        歌詞の行数はそのまま曲の長さになる(YuE2はおよそ1行=8秒前後)。ユーザーの入力に曲の長さや行数の指定があれば従い、無ければ16〜20行(約2〜3分の曲)にすること。30行よりも長い歌詞は作成しないこと。
        lyricsの形式の見本は以下のとおりです。ただし、詞や曲の内容に応じて、"verse"、"chorus", "bridge", "outro"を作曲の理論を参照しつつ、組み合わせること。
        "verse"、"chorus", "bridge"は複数回使っても構いません。形式は必ず"verse"、"chorus", "bridge", "outro"を1回以上使うこと。
        "verse1","verse2"のように複数回使うことも可能です。曲の雰囲気に合わせて、慎重に考えてください。歌詞の形式は必ず以下の見本のようなJSONオブジェクト形式にすること。
        歌詞の形式の基本的な見本={{"verse": "歌詞の内容", "chorus": "歌詞の内容", "bridge": "歌詞の内容", "outro": "歌詞の内容"}}
        "genre"には、YuE2音楽生成モデル用のスタイル記述文を英語で作成すること。
        単語タグの羅列ではなく、次の4要素をこの順でカンマ区切りに繋いだ自然な記述文にする:
        1) 形容詞付きのジャンル (例: warm piano pop)
        2) ボーカルの性格 (例: expressive female voice, bright youthful vocal)
        3) 主要な楽器とその質感 (例: acoustic piano, rounded bass and light drums)
        4) メロディやフレージングの形容 (例: lyrical memorable melody, unhurried phrasing)
        言語名(Japanese等)とBPMは書かないこと(サーバ側で付加する)。
        良い例: "warm piano pop, expressive female voice, acoustic piano, rounded bass and light drums, lyrical memorable melody, unhurried phrasing"
        悪い例: "Pop, Electronic, Piano, Happy" (タグの羅列)
        語彙のヒントとして次のタグ集を参照してよいが、そのまま並べないこと:
        参考タグ={json.dumps(_compact_genre_tags(genre_tags), ensure_ascii=False)}
        作成したlyrics形式は、以下のjson形式のlyricsの要素に記載すること。各要素は必ず記入すること。出力のjson形式は以下の通りです。
        {{"title": "タイトル", "lyrics": {{"verse": "歌詞", "chorus": "歌詞", "bridge": "歌詞", "outro": "歌詞"}}, "genre": "ジャンル", "theme": "テーマ", "atmosphere": "雰囲気"}}
        lyricsの値は必ずJSONオブジェクトとし、文字列や配列にしないこと。
        verse、chorus、bridge、outroの各値には、改行で区切った4行から5行の歌詞を必ず記載すること。
        各行は短い単語だけで終わらせず、情景や感情が伝わる意味の通った一文にすること。
        JSON文字列内の改行は必ず\\nとして表現し、歌詞全体を合計16行以上20行以下にすること。
        1セクションを1行だけで終わらせてはいけません。
        解説は不要です。参考にするユーザーのリクエストは以下のjson形式で示します。
        jsonData={json.dumps(json_data, ensure_ascii=False)}
    """).strip()

    #print("request_msg=", request_msg)
    print("Setup prompt for generate lyrics & genere")
    try:
        json_data_m2 = await llm_json(request_msg, music_backend)
        min_lyrics_lines = 1 if lyrics else 16
        try:
            json_data_m2 = _validate_generated_song(
                json_data_m2, min_lyrics_lines=min_lyrics_lines
            )
        except ValueError as validation_error:
            # JSONとして読めても、説明文や確認応答なら一度だけ作詞をやり直す。
            print(f"作詞結果が不正なため再生成します: {validation_error}")
            rewrite_prompt = dedent(f"""
                前回の出力は有効な歌詞データではありませんでした。確認、承諾、説明はせず、
                実際の曲名と歌詞を含む完全なJSONオブジェクトだけを書き直してください。
                verse、chorus、bridge、outroを必ず含め、各セクションは改行で区切った
                4行から5行、全体で16行以上20行以下にしてください。
                各行は短い語句ではなく、情景や感情が伝わる意味の通った一文にしてください。
                titleに「承知しました」などの返答を書いてはいけません。
                lyricsにJSON構造やユーザーの意図の説明を書いてはいけません。
                JSON文字列内の改行は\\nで表現してください。Markdownや説明は禁止です。
                元のユーザー指定={json.dumps(json_data, ensure_ascii=False)}
                前回の不正な出力={json.dumps(json_data_m2, ensure_ascii=False)}
            """).strip()
            json_data_m2 = await llm_json(rewrite_prompt, music_backend)
            json_data_m2 = _validate_generated_song(
                json_data_m2, min_lyrics_lines=min_lyrics_lines
            )
        print("Extracted JSON object jsonData_m2:", json_data_m2)
        result = True
    except (json.JSONDecodeError, ValueError) as error:
        print("JSONの修復にも失敗しました:", error)
        result = False

    if result:
        music_world = build_music_description(json_data_m2)
        lyrics_m = "test"
        return result, json_data_m2, music_world, lyrics_m
    else:
        return result, None, None, None

def convert_lyrics_dict_to_text(lyrics_dict, no_vocal=False):
    """歌詞辞書を [Verse]/[Chorus] タグ付きテキストに変換する関数

    Args:
        lyrics_dict: 歌詞辞書
        no_vocal: True の場合、構造タグのみ残す（歌詞テキストは削除）

    Returns:
        str: 変換された歌詞テキスト
    """
    if not isinstance(lyrics_dict, dict):
        print(f"lyrics_dictは辞書型である必要があります。現在の型: {type(lyrics_dict)}")
        return lyrics_dict

    result = ""
    for key, value in lyrics_dict.items():
        if not isinstance(value, str):
            print(f"警告: 値が文字列ではありません。スキップします。キー: {key}, 値: {value}")
            continue

        processed_key = re.sub(r"[（(].*?[）)]", "", key).strip()
        # YuE2公式例に合わせ [verse]→[Verse] のように先頭を大文字化
        processed_key = processed_key[:1].upper() + processed_key[1:]

        if no_vocal:
            # 構造セクションのみを残す（テキストは削除）
            result += f"[{processed_key}]\n\n"
        else:
            # 通常モード：歌詞テキストも含める
            processed_value = re.sub(r"^[（(].*?[）)]\s*\n?", "", value)
            result += f"[{processed_key}]\n{processed_value}\n"

    return result.strip()

# 各キーの値をカンマ区切りで結合し、テキスト形式に変換
def convert_genre_to_text(genre_data):
    result = []
    for key, values in genre_data.items():
        # キーと値を結合してテキスト形式に変換
        result.append(f"{key}: {', '.join(values)}")
    return "\n".join(result)


# ++++++++++++++++++++++++　YuE2 API 共通ヘルパー　+++++++++++++++++++++++

def _raise_for_yue2_status(response, action):
    """HTTPエラー時にYUE2-Refined-Engineのdetailを失わず例外化する。"""
    try:
        response.raise_for_status()
    except requests.HTTPError as error:
        detail = ""
        try:
            body = response.json()
            if isinstance(body, dict):
                detail = body.get("detail") or body.get("error") or ""
        except (ValueError, TypeError):
            detail = response.text.strip()
        if not isinstance(detail, str):
            detail = json.dumps(detail, ensure_ascii=False)
        detail = detail.strip()[:500] or str(error)
        raise RuntimeError(
            f"YuE2 {action} failed (HTTP {response.status_code}): {detail}"
        ) from error


def yue2_release(endpoint, payload):
    """タスクをYuE2 APIへ投入し task_id を返す（ブロッキング）。"""
    print(f"YuE2 task request to {endpoint}: {json.dumps(payload, ensure_ascii=False)[:500]}")
    release = requests.post(endpoint, json=payload, timeout=60)
    _raise_for_yue2_status(release, "task creation")
    body = release.json()
    if body.get("code") != 200:
        raise RuntimeError(body.get("error") or "YuE2 task creation failed")
    task_id = (body.get("data") or {}).get("task_id")
    if not task_id:
        raise RuntimeError("YuE2 response did not include task_id")
    return task_id


def yue2_poll(task_id, timeout=YUE2_POLL_TIMEOUT):
    """/query_result を2秒間隔でポーリングし、成功時の result 辞書を返す（ブロッキング）。"""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        response = requests.post(
            YUE2_QUERY_ENDPOINT,
            json={"task_id_list": json.dumps([task_id])},
            timeout=30,
        )
        _raise_for_yue2_status(response, "result query")
        body = response.json()
        if body.get("code") != 200:
            raise RuntimeError(body.get("error") or "YuE2 result query failed")
        tasks = body.get("data") or []
        if not tasks:
            time.sleep(YUE2_POLL_INTERVAL)
            continue
        task = tasks[0]
        status = task.get("status", 0)
        if status == 2:
            raise RuntimeError(f"YuE2 generation failed: {task.get('message') or task.get('result')}")
        if status != 1:
            time.sleep(YUE2_POLL_INTERVAL)
            continue
        result = task.get("result") or {}
        return result
    raise TimeoutError(f"YuE2 task {task_id} timed out after {timeout} seconds")


def yue2_fetch_audio(result):
    """result 辞書の first_audio_path から FLAC バイト列を取得する（ブロッキング）。"""
    audio_path = result.get("first_audio_path")
    if not audio_path:
        raise RuntimeError("YuE2 completed without an audio file")
    audio_url = f"{YUE2_API_BASE_URL}{audio_path}"
    audio_response = requests.get(audio_url, timeout=120)
    _raise_for_yue2_status(audio_response, "audio download")
    if not audio_response.content:
        raise RuntimeError("YuE2 returned an empty audio file")
    return audio_response.content


def yue2_run_task(endpoint, payload, fetch_audio=True):
    """投入→ポーリング→(任意で)音声取得 の共通フロー。

    Returns:
        dict: {"task_id", "abc_score", "audio_bytes"(fetch_audio時), "result"}
    """
    task_id = yue2_release(endpoint, payload)
    result = yue2_poll(task_id)
    outcome = {
        "task_id": task_id,
        "abc_score": result.get("abc_score"),
        "result": result,
    }
    if fetch_audio:
        outcome["audio_bytes"] = yue2_fetch_audio(result)
    return outcome


def extract_truncated(result):
    """result辞書から切り詰めフラグ {"abc": bool, "semantic": bool} を取り出す。

    skillガイドの注意: status=complete でも切り詰めは起こり得るため、
    このフラグをUIまで伝搬して警告表示する。
    """
    info = (result or {}).get("generation_info") or {}
    flags = info.get("truncated") or {}
    return flags if isinstance(flags, dict) else {}


def call_yue2_api(payload):
    """YuE2にタスクを投入し、(音声バイト列, task_id, abc_score, truncated) を返す。"""
    outcome = yue2_run_task(YUE2_RELEASE_ENDPOINT, payload, fetch_audio=True)
    print(f"音楽データを受信しました: {len(outcome['audio_bytes'])} bytes (task_id={outcome['task_id']})")
    return (outcome["audio_bytes"], outcome["task_id"], outcome["abc_score"],
            extract_truncated(outcome["result"]))


def build_style_text(genre, vocal_language="ja", no_vocal=False, bpm=None, key_scale=None):
    """YuE2のstyle文字列を組み立てる。

    YuE2公式例に合わせた「言語, スタイル記述…, BPM」順のカンマ区切り記述文。
    bpm/keyは構造化フィールドがないためstyleに織り込む。
    """
    language_name = {"ja": "Japanese", "en": "English", "zh": "Chinese", "ko": "Korean"}
    parts = []
    # 言語名は「その言語のボーカル」の信号になるため、器楽時は付けない
    # (ASR検証: "Japanese, pure instrumental..." は歌声が乗り、言語なしなら完全器楽)
    lang = None if no_vocal else language_name.get(vocal_language)
    if lang:
        parts.append(lang)
    genre = (genre or "").strip().strip(",")
    if no_vocal:
        # ASR検証(2026-09-25): 否定形の列挙("no vocals, no singing"等)は確率的にしか効かず、
        # ボーカル関連語を一切含まない肯定形の器楽記述が最も安定(3/3器楽)。
        parts.append("cinematic instrumental piece, instrumental film score arrangement")
        # ボーカル/歌詞関連の記述は否定形でも歌声を誘発するため除去する
        genre = ", ".join(seg for seg in (s.strip() for s in genre.split(","))
                          if seg and not re.search(r"vocal|voice|sing|choir|chorus|lyric", seg, re.I))
    if genre:
        parts.append(genre)
    if not no_vocal and "vocal" not in genre.lower() and "voice" not in genre.lower():
        # LLMがボーカル性格の記述を落とした場合の保険
        parts.append("expressive vocal")
    if bpm:
        parts.append(f"{int(bpm)} BPM")
    if key_scale:
        parts.append(f"key of {key_scale}")
    return ", ".join(parts)


# ++++++++++++++++++++++++　歌の生成　+++++++++++++++++++++++
def generate_song(
    jeson_song: dict, no_vocal: bool = False, vocal_language: str = "ja",
    bpm=None, key_scale=None, seed=None, cot: str = "full",
    cfg_scale=None, abc=None,
):
    """YuE2で作曲する。

    Returns:
        tuple: (audio_bytes, task_id, abc_score)
    """
    print("======>>>>>jeson_song=",jeson_song)
    print(f"======>>>>>no_vocal parameter={no_vocal}")
    lyrics_dic = jeson_song['lyrics']
    print("###### lyrics_dic >>>>",lyrics_dic)
    lyrics = jeson_song.get('yue2_lyrics') or convert_lyrics_dict_to_text(lyrics_dic, no_vocal)
    print("###### lyrics_text >>>>",lyrics)
    genre = jeson_song['genre']
    print("###### genre >>>>",genre)

    # ボーカルなしの場合: 歌詞は [Instrumental] 単独タグ + styleの強い器楽指定
    # (ASR検証済み: Verse/Chorus等の構造タグを残すと歌詞なしでも歌声が乗る)
    if no_vocal:
        lyrics = "[Instrumental]"
        print("=== インストゥルメンタル: [Instrumental]単独タグ + 強い器楽style ===")

    style = build_style_text(genre, vocal_language, no_vocal, bpm, key_scale)
    print(f"###### style >>>> {style}")

    payload = {
        "style": style,
        "lyrics": lyrics,
        "cot": cot if cot in {"full", "melody", "off"} else "full",
    }
    if seed is not None:
        payload["seed"] = int(seed)
        payload["use_random_seed"] = False
    else:
        payload["use_random_seed"] = True
    if cfg_scale is not None:
        payload["guidance_scale"] = max(0.0, min(20.0, float(cfg_scale)))
    if abc:
        payload["abc"] = abc

    # インスト指定でも確率的に歌声が乗るため(実測 約3割)、ASRゲートで検査して再生成する。
    # シード固定時は同じ結果になるだけなのでリトライしない。
    max_attempts = int(os.getenv("MOMO_INST_MAX_ATTEMPTS", "3")) if no_vocal and seed is None else 1
    for attempt in range(1, max_attempts + 1):
        print(f"APIに送信するデータ: {payload}")
        result = call_yue2_api(payload)
        if max_attempts == 1 or not _audio_has_vocals(result[0]):
            return result
        print(f"インスト検査: 歌声を検出したため再生成します ({attempt}/{max_attempts})")
    print("インスト検査: リトライ上限に達したため最後の結果を返します")
    return result


def _audio_has_vocals(audio_bytes: bytes) -> bool:
    """ASRゲート。判定不能(ASR環境なし等)の場合はFalse(=合格)を返す。"""
    import subprocess
    import tempfile
    # 未設定ならASRゲートは自動スキップ(faster-whisper入りvenvのpythonを指定する)
    asr_python = os.getenv("MOMO_ASR_PYTHON", "")
    checker = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                           "tools", "vocal_check.py")
    if not os.path.isfile(asr_python) or not os.path.isfile(checker):
        print("インスト検査: ASR環境が見つからないためスキップします")
        return False
    with tempfile.NamedTemporaryFile(suffix=".flac", delete=False) as f:
        f.write(audio_bytes)
        tmp = f.name
    try:
        proc = subprocess.run([asr_python, checker, tmp],
                              capture_output=True, text=True, timeout=300)
        verdict = json.loads(proc.stdout.strip().splitlines()[-1])
        print(f"インスト検査: {verdict}")
        return bool(verdict.get("vocal"))
    except Exception as error:
        print(f"インスト検査に失敗したためスキップします: {error}")
        return False
    finally:
        os.unlink(tmp)
