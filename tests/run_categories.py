"""Categories by language, theme and singer; nursery songs; daily picks; the tidy settings panel.

    python3 tests/run_categories.py index.html src/bank.txt
"""
import re, sys, os
exec(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "harness12.py"), encoding="utf-8").read())
results = []
def theme(pg, k):
    # themes show one region at a time: open the theme's region first, then tap it
    g = pg.evaluate("k => __erg.THEMES.find(t => t[0] === k)[3]", k)
    pg.click(f'#chips-cat .th-regions button[data-region="{g}"]'); pg.click(f'#chips-cat button[data-theme="{k}"]')
def check(name, cond, info=""):
    results.append((name, bool(cond), info)); print(("PASS " if cond else "FAIL ") + name + (f"  [{info}]" if info else ""))

with sync_playwright() as p:
    b = p.chromium.launch()
    c, pg = new_page(b); pg.goto(GAME.as_uri() + "?debug"); pg.wait_for_selector("#home.active")

    # ================= DATA =================
    d = pg.evaluate("""() => {
      const E = __erg, B = E.BANK, out = {};
      out.theme = Object.fromEntries(E.THEMES.map(t => [t[0], B.filter(t[4]).length]));
      // a theme never mixes languages from different regions
      const region = { zh: ['zh', 'tw', 'yue'], zhmood: ['zh', 'tw', 'yue'], zhtv: ['zh', 'tw', 'yue'], yue: ['yue'], jp: ['jp'], kr: ['kr'], en: ['en'], score: ['zh', 'tw', 'yue', 'en', 'kr', 'jp', 'ot'] };   // 其他 contains playlists that cross languages
      // where a song comes from: 類型《作品》; a film melody's answer is the film
      const pirate = B.find(s => s.score && s.track === "He's a Pirate"), titanic = B.find(s => s.title === 'My Heart Will Go On');
      out.src = { pirate: pirate && [pirate.title, pirate.track, E.workText(pirate), E.appleTerm(pirate)], titanic: titanic && E.workText(titanic),
        ost: B.filter(s => s.tags.some(t => t === 'ost' || t === 'anime')).length, ostSrc: B.filter(s => s.tags.some(t => t === 'ost' || t === 'anime') && s.work).length,
        score: B.filter(s => s.score).length, scoreRecent: B.filter(s => s.score && s.year >= 1985).length,
        scoreWorks: new Set(B.filter(s => s.score).map(s => s.title)).size,
        scoreLang: E.poolSel({ by: 'lang', cats: ['zh','tw','yue','en','kr','jp','ot'] }, 1900, 2100).filter(s => s.score).length,
        scoreSinger: E.SINGERS.some(x => x[0] === 'John Williams'),
        scoreOpts: (() => { const p = B.filter(s => s.score); return E.buildOptions(p[0], 6, 'normal', Math.random, null, p).filter(o => !o.score).length; })(),
        typed: pirate && [E.typedMatch('神鬼奇航', pirate), E.typedMatch("he's a pirate", pirate), E.typedMatch('加勒比海盜', pirate)] };
      out.mixed = E.THEMES.filter(t => B.filter(t[4]).some(s => !region[t[3]].includes(s.cat))).map(t => t[0]);
      out.groups = [...new Set(E.THEMES.map(t => t[3]))];
      const ktv = E.poolSel({ by: 'theme', themes: ['ktv100'] }, 1900, 2100);
      out.ktv = [ktv.length, [...new Set(ktv.map(s => s.cat))].sort(), ktv.every(s => !s.kids && !s.score && !s.extra)];
      out.asian = [E.THEMES.find(t => t[0] === 'kr-boy')[4](B.find(s => s.title === 'Monster' && s.artist === 'EXO')),
        E.THEMES.find(t => t[0] === 'kr-girl')[4](B.find(s => s.title === 'Black Mamba' && s.artist === 'aespa')),
        E.poolSel({ by: 'singer', singers: ['Jung Kook'] }, 1900, 2100).some(s => s.title === 'Seven')];
      const cyndi = B.find(s => s.title === '我會好好的' && s.artist === '王心凌');
      out.dailyRelease = [E.dailyPool('2026-12-10').includes(cyndi), E.dailyPool('2026-12-11').includes(cyndi),
        E.poolSel({ by: 'lang', cats: ['zh'] }, 1900, 2100).includes(cyndi)];
      out.renamed = E.poolSel(E.cleanSel({ by: 'theme', themes: ['anime'] }), 1900, 2100).length;   // a saved key from before
      out.year0 = B.filter(s => !s.year).length;
      const langAll = E.poolSel({ by: 'lang', cats: ['zh','tw','yue','en','kr','jp','ot'] }, 1900, 2100);
      out.kidsInLang = langAll.filter(s => s.kids).length;
      out.extraInLang = langAll.filter(s => s.extra && !s.tags.includes('hit')).length;     // a song marked hit comes up wherever else it belongs
      out.curated = {
        hidden: langAll.filter(s => s.tags.includes('lang-x') && !s.tags.includes('hit')).length,
        cuts: ['隱形人|孫燕姿', '新的心跳|鄧紫棋', '一半|薛之謙', '點水|楊丞琳', '伯樂|林宥嘉', '眼色|林宥嘉', '透露|五月天', '恆星的恆心|五月天', '生存以上生活以下|五月天', '娛樂天空|陳奕迅', '身後|張惠妹', '春雨裡洗過的太陽|王力宏', '側面|張國榮', '大熱|張國榮', '不可一世|Beyond', '萬一你是個好人|林家謙', 'Hold My Hand|IU'].filter(key =>
          !B.some(s => s.key === key) || langAll.some(s => s.key === key)),
        hits: ['離開我的依賴|王艷薇', '軋車|五月天', '漫步人生路|鄧麗君', 'Man I Need|Olivia Dean',
               'Good Goodbye|HWASA', 'Soranji|Mrs. GREEN APPLE', 'DtMF|Bad Bunny'].every(key =>
          langAll.some(s => s.key === key)),
        language: ['眉飛色舞|鄭秀文', '短髮|梁詠琪', '記事本|陳慧琳'].every(key =>
          langAll.some(s => s.key === key && s.cat === 'zh')),
        daily: E.dailyPool('2026-12-14').some(s => s.key === '神話情話|周華健、齊豫' && s.cat === 'zh') &&
          !E.dailyPool('2026-12-15').some(s => s.key === '神話情話|周華健、齊豫') &&
          !E.dailyPool('2026-12-14').some(s => s.key === '離開我的依賴|王艷薇'),
      };
      out.extra = B.filter(s => s.extra).length;
      out.extraInThemes = E.poolSel({ by: 'theme', themes: E.THEMES.map(t => t[0]) }, 1900, 2100).filter(s => s.extra).length;
      out.kids = B.filter(s => s.kids).map(s => s.cat + '|' + s.artist);
      out.singers = E.SINGERS.map(s => s[0]);
      out.singerGroups = Object.fromEntries(E.SINGERS.map(([name, , groups]) => [name, groups]));
      out.specialists = Object.fromEntries(['五月天','李聖傑','張宇','劉若英','莫文蔚','范瑋琪','林憶蓮']
        .map(a => [a, E.poolSel({ by: 'singer', singers: [a] }, 1900, 2100).length]));
      out.maydayLanguage = Object.fromEntries(B.filter(s => s.artist === '五月天' && ['九號球','軋車','出頭天'].includes(s.title)).map(s => [s.title, s.cat]));
      out.newPools = ['八三夭','盧廣仲','孫淑媚','Adele','Stray Kids'].map(name => E.poolSel({ by: 'singer', singers: [name] }, 1900, 2100).length);
      const packageSong = B.find(s => s.title === '愛的套餐' && s.artist === '王心凌');
      const idolSongs = E.poolSel({ by: 'theme', themes: ['zh-idol'] }, 1900, 2100);
      out.dramaFixes = [!packageSong.work && !idolSongs.includes(packageSong) && langAll.includes(packageSong),
        ['愛的天國','愛情加油'].every(title => idolSongs.some(s => s.title === title && s.work.name === '天國的嫁衣')),
        idolSongs.find(s => s.title === '心願便利貼').artists.includes('吳忠明')];
      out.singerMin = Math.min(...E.SINGERS.map(s => s[1]));
      out.lee = E.poolSel({ by: 'singer', singers: ['李聖傑'] }, 1900, 2100).length;
      out.leeExtra = E.poolSel({ by: 'singer', singers: ['李聖傑'] }, 1900, 2100).filter(s => s.extra).length;
      out.jay = E.poolSel({ by: 'singer', singers: ['周杰倫'] }, 1900, 2100).length;
      out.jayAll = B.filter(s => s.artists.includes('周杰倫')).length;
      // choices come from the songs being played
      const jayPool = E.poolSel({ by: 'singer', singers: ['周杰倫'] }, 1900, 2100);
      const animePool = E.poolSel({ by: 'theme', themes: ['jp-anime'] }, 1900, 2100);
      const zhPool = E.poolSel({ by: 'lang', cats: ['zh'] }, 1900, 2100);
      let jayBad = 0, animeBad = 0, kidsBad = 0, zhKids = 0, full = 0, n = 0;
      for (let i = 0; i < 300; i++){
        for (const diff of ['easy', 'normal', 'hard']){
          const s1 = jayPool[i % jayPool.length], o1 = E.buildOptions(s1, 9, diff, Math.random, null, jayPool);
          jayBad += o1.filter(o => !o.artists.includes('周杰倫')).length; full += o1.length === 9; n++;
          const s2 = animePool[i % animePool.length], o2 = E.buildOptions(s2, 9, diff, Math.random, null, animePool);
          animeBad += o2.filter(o => !o.tags.includes('anime')).length; full += o2.length === 9; n++;
          const kids = B.filter(s => s.kids), s3 = kids[i % kids.length], o3 = E.buildOptions(s3, 6, diff, Math.random, null);
          kidsBad += o3.filter(o => !o.kids).length;
          const s4 = zhPool[i % zhPool.length], o4 = E.buildOptions(s4, 9, diff, Math.random, null, zhPool);
          zhKids += o4.filter(o => o.kids).length;
        }
      }
      Object.assign(out, { jayBad, animeBad, kidsBad, zhKids, full: full === n });
      // daily picks: no kids or anime songs, no singer twice in a row of five, stable when songs are added
      const dpool = B.filter(s => s.cat === 'zh' && !s.kids && !s.extra && !s.tags.includes('anime'));
      let stable = 0, spread = 0, days = 0;
      for (let k = 1; k <= 30; k++){
        const day = '2026-12-' + String(k).padStart(2, '0'), a = E.dailyOrder(dpool, day).slice(0, 5);
        const drop = dpool.filter(s => !a.includes(s)).slice(7, 47);          // pretend these 40 songs were added later
        const b5 = E.dailyOrder(dpool.filter(s => !drop.includes(s)), day).slice(0, 5);
        days++; if (a.map(s => s.id).join() === b5.map(s => s.id).join()) stable++;
        if (new Set(a.flatMap(s => s.artists)).size === a.flatMap(s => s.artists).length) spread++;
      }
      Object.assign(out, { stable, spread, days });
      return out;
    }""")
    check("themes: 20+ themes, each with enough songs", len(d["theme"]) >= 20 and all(v >= 18 for v in d["theme"].values()), d["theme"])
    check("themes: grouped by region, none mixes regions", d["groups"] == ["zhtv", "zh", "zhmood", "yue", "jp", "kr", "en", "score"] and not d["mixed"], (d["groups"], d["mixed"]))
    check("KTV: 100 mainstream picks across Mandarin, Taiwanese and Cantonese", d["ktv"] == [100, ["tw", "yue", "zh"], True], d["ktv"])
    check("K-pop: EXO and aespa reach their group themes, Seven is in Jung Kook's own pool", all(d["asian"]) and d["theme"]["kr-boy"] >= 130 and d["theme"]["kr-girl"] >= 130, d["asian"])
    check("new Mandarin songs enter the language pool before the next daily challenge", d["dailyRelease"] == [False, True, True], d["dailyRelease"])
    SR = d["src"]
    check("source: 主題歌標出作品（電影《鐵達尼號》），幾乎每首都有", SR["titanic"] == "出自電影《鐵達尼號》" and SR["ostSrc"] >= SR["ost"] - 10, SR)
    check("電影旋律: answer is the film, the piece is searched by its own name", SR["pirate"] == ["神鬼奇航", "He's a Pirate", "電影・配樂〈He's a Pirate〉", "Klaus Badelt He's a Pirate"], SR["pirate"])
    check("電影旋律: 30+ films (20+ since 1985), one piece per film", SR["score"] >= 30 and SR["scoreRecent"] >= 20 and SR["scoreWorks"] == SR["score"], SR)
    check("電影旋律: only in its theme (not languages, not singers); wrong choices are films", SR["scoreLang"] == 0 and not SR["scoreSinger"] and SR["scoreOpts"] == 0, SR)
    check("電影旋律: typing the film (or the piece) counts", SR["typed"] == [True, True, True], SR["typed"])
    check("themes: the asked-for ones exist", all(k in d["theme"] for k in ["jp-anime", "disney", "zh-rap", "kr-boy", "kr-girl", "kr-ost"]) and d["theme"]["zh-rap"] >= 25 and d["theme"]["disney"] >= 30)
    check("kids songs: Taiwanese only (YOYO and friends), every song has a year", d["year0"] == 0 and len(d["kids"]) >= 35 and all(k.startswith("zh|") for k in d["kids"]) and sum("YOYO" in k for k in d["kids"]) >= 35, d["kids"][:3])
    check("kids songs never mix into the language categories", d["kidsInLang"] == 0)
    check("special songs stay out of the language categories", d["extra"] > 150 and d["extraInLang"] == 0, f'{d["extra"]} special, {d["extraInLang"]} leaked')
    check("special songs do come up in themes", d["extraInThemes"] > 30, d["extraInThemes"])
    check("singers: only singers with 20+ songs", len(d["singers"]) >= 33 and d["singerMin"] >= 20, (len(d["singers"]), d["singerMin"]))
    check("singers: expanded catalogues and five newly selectable artists", all(d["specialists"][a] >= n for a, n in {"五月天": 120, "李聖傑": 60, "張宇": 50, "劉若英": 30, "莫文蔚": 35, "范瑋琪": 30, "林憶蓮": 35}.items()) and all(a in d["singers"] for a in d["specialists"]), d["specialists"])
    check("singers: Taiwan tracks and the Mandarin 九號球 use their actual languages", d["maydayLanguage"] == {"九號球": "zh", "軋車": "tw", "出頭天": "tw"}, d["maydayLanguage"])
    check("singers: at most two groups", all(1 <= len(g) <= 2 for g in d["singerGroups"].values()) and d["singerGroups"]["李玟"] == ["zh", "en"])
    check("singers: one or two songs keep an artist in their main group", d["singerGroups"]["盧廣仲"] == ["zh"] and d["singerGroups"]["BLACKPINK"] == ["kr"])
    hidden = pg.evaluate("""() => { const sing = new Set(__erg.SINGERS.map(x => x[0]));
      return __erg.BANK.filter(s => (s.extra || s.tags.includes('lang-x')) && !s.kids && !__erg.THEMES.some(t => t[4](s)) && !s.artists.some(a => sing.has(a))).map(s => s.title + '|' + s.artist); }""")
    check("every song kept out of the language pools still comes up in some theme or singer", not hidden, hidden[:5])
    check("curated language pools exclude deep cuts and include hits across all seven languages", d["curated"]["hidden"] == 0 and not d["curated"]["cuts"] and d["curated"]["hits"], d["curated"])
    check("language corrections and new hits preserve the previous daily pool", d["curated"]["language"] and d["curated"]["daily"], d["curated"])
    check("singers: new ones added", all(a in d["singers"] for a in ["張惠妹", "江蕙", "田馥甄", "伍佰", "Beyond", "Ed Sheeran", "IU", "TWICE", "王心凌", "EXO", "SEVENTEEN", "aespa", "Jung Kook", "SE7EN", "許富凱"]), d["singers"])
    check("singers: 李聖傑 has a category with deep cuts", "李聖傑" in d["singers"] and d["lee"] >= 20 and d["leeExtra"] >= 10, (d["lee"], d["leeExtra"]))
    check("new singer categories have enough tracks for a full game", all(n >= 20 for n in d["newPools"]), d["newPools"])
    check("蕭煌奇 and 王識賢 can both be picked under 台語", all('tw' in d["singerGroups"][a] for a in ['蕭煌奇','王識賢']))
    check("all twelve expanded artists have solo singer categories", all(a in d["singers"] for a in ["陳奕迅", "溫嵐", "辛曉琪", "古巨基", "張信哲", "蕭亞軒", "李玟", "張震嶽", "戴佩妮", "江美琪", "周蕙", "伍思凱"]))
    check("陳奕迅, 古巨基 and 林憶蓮 can be browsed under both 粵語 and 華語", all(set(d["singerGroups"][a]) == {'zh', 'yue'} for a in ["陳奕迅", "古巨基", "林憶蓮"]))
    check("五月天 and 張宇 can be browsed under both 華語 and 台語", all(d["singerGroups"][a] == ['zh', 'tw'] for a in ['五月天', '張宇']))
    check("idol drama credits and Mandarin-language availability", all(d["dramaFixes"]), d["dramaFixes"])
    check("singers: a singer's pool is all their songs", d["jay"] == d["jayAll"] > 60, f'{d["jay"]}/{d["jayAll"]}')
    check("choices: a 周杰倫 game only offers 周杰倫 songs", d["jayBad"] == 0, d["jayBad"])
    check("choices: an anime game only offers anime songs", d["animeBad"] == 0, d["animeBad"])
    check("themes: an old saved key (anime) still works", d["renamed"] >= 60, d["renamed"])
    check("choices: a nursery song gets nursery-song choices", d["kidsBad"] == 0, d["kidsBad"])
    check("choices: a 華語 game never offers nursery songs", d["zhKids"] == 0, d["zhKids"])
    check("choices: always the full number", d["full"])
    check("daily: no singer twice in the 5 songs", d["spread"] == d["days"], f'{d["spread"]}/{d["days"]}')
    check("daily: adding songs rarely changes a day's songs", d["stable"] >= 24, f'{d["stable"]}/{d["days"]}')

    # ================= HOME UI =================
    check("home: settings start on 依語言 with 7 languages", pg.locator("#tabs-by button.on").inner_text() == "依語言" and pg.locator("#chips-cat button").count() == 7)
    if pg.locator("#more-opts").get_attribute("open") is not None: pg.click("#more-opts summary")     # the test harness opens it
    check("home: difficulty etc. folded into one line", "普通" in pg.inner_text("#more-sum") and "9 選 1" in pg.inner_text("#more-sum") and pg.locator("#seg-diff").is_hidden(), pg.inner_text("#more-sum"))
    pg.click("#more-opts summary"); check("home: the fold opens", pg.locator("#seg-diff").is_visible())
    pg.click('#tabs-by button[data-by="theme"]')
    regions = pg.evaluate("[...document.querySelectorAll('#chips-cat .th-regions button')].map(b => b.dataset.region)")
    shown = pg.evaluate("[...document.querySelectorAll('#chips-cat button[data-theme]')].filter(b => b.offsetParent).map(b => b.dataset.theme)")
    check("home: 依主題 starts with nothing picked, one region at a time (華語 first), all themes behind 8 region tabs", pg.locator("#chips-cat button[data-theme]").count() == len(d["theme"]) and regions == ["zh", "zhmood", "zhtv", "yue", "jp", "kr", "en", "score"]
          and pg.text_content("#chips-cat .th-regions button.cur") == "華語" and pg.locator("#chips-cat button[data-theme].on").count() == 0
          and shown == pg.evaluate("__erg.THEMES.filter(t => t[3] === 'zh').map(t => t[0])") and "還沒選主題" in pg.inner_text("#pick-sum"), (regions, shown, pg.inner_text("#pick-sum")))
    pg.click("#btn-start"); pg.wait_for_timeout(300)
    check("home: start with no theme says to pick one and doesn't start", "先選一個主題" in pg.inner_text("#toast-top") and pg.locator("#home.active").count() == 1 and not pg.is_disabled("#btn-start"), pg.inner_text("#toast"))
    theme(pg, "zh-idol")
    hs = []
    for g in regions:
        pg.click(f'#chips-cat .th-regions button[data-region="{g}"]'); hs.append(pg.evaluate("document.querySelector('#chips-cat').getBoundingClientRect().height"))
    check("home: the theme picker stays short on a phone (every region under 460 px)", max(hs) < 460, hs)
    theme(pg, "kids")
    check("home: 其他 shows YOYO, KTV and its other themes; the region tab counts picks", pg.evaluate("[...document.querySelectorAll('#chips-cat button[data-theme]')].filter(b => b.offsetParent).map(b => b.dataset.theme)") == ["xmas", "ktv100", "tw-ktv", "game", "sport", "score", "kids"]
          and pg.text_content("#chips-cat .th-regions button.cur") == "其他1" and pg.text_content('#chips-cat .th-regions button[data-region="zhtv"]') == "華語影視1")
    theme(pg, "zh-idol")
    check("home: kids-only count", re.search(r"共 (\d+) 首", pg.inner_text("#pick-sum")) and int(re.search(r"共 (\d+) 首", pg.inner_text("#pick-sum")).group(1)) == d["theme"]["kids"], pg.inner_text("#pick-sum"))
    theme(pg, "kids")
    check("home: every theme can be turned off again", pg.locator("#chips-cat button[data-theme].on").count() == 0 and "還沒選主題" in pg.inner_text("#pick-sum"))
    pg.click('#tabs-by button[data-by="singer"]')
    singer_groups = pg.locator("#chips-cat button[data-singer-region]").all_inner_texts()
    check("home: singer groups start with Mandarin, Taiwanese, Cantonese, Korean, Western", singer_groups[:5] == ["華語", "台語", "粵語", "韓國", "西洋"], singer_groups)
    check("home: singer search suggests 周杰倫 and 李聖傑", pg.get_attribute("#singer-search", "placeholder") == "搜尋歌手，例如 周杰倫、李聖傑")
    check("home: 依歌手 shows 12 singers + 更多歌手", pg.locator("#chips-cat button[data-singer]").count() == 12 and pg.locator("#chips-cat .more-btn").count() == 1)
    pg.click("#chips-cat .more-btn")
    check("home: 更多歌手 shows all singers in the current group", pg.locator("#chips-cat button[data-singer]").count() == sum("zh" in g for g in d["singerGroups"].values()))
    check("home: 依歌手 starts with nothing picked", pg.locator("#chips-cat button[data-singer].on").count() == 0 and "還沒選歌手" in pg.inner_text("#pick-sum"))
    phone = pg.viewport_size; pg.set_viewport_size({"width": 1440, "height": 860}); pg.wait_for_timeout(200)
    zh, seen, pages = [n for n, g in d["singerGroups"].items() if "zh" in g], [], 1
    while True:
        seen += pg.eval_on_selector_all("#chips-cat button[data-singer]", "e => e.map(x => x.dataset.singer)")
        if pg.locator('#chips-cat [data-page="1"]').is_disabled(): break
        pg.click('#chips-cat [data-page="1"]'); pages += 1
    check("home on a computer: every Mandarin singer within a few pages", sorted(seen) == sorted(zh) and pages == -(-len(zh) // 56), (pages, len(seen), len(zh)))
    pg.set_viewport_size(phone); pg.wait_for_timeout(200)
    pg.click('#chips-cat button[data-singer-region="tw"]')
    check("home: Taiwanese singers listed separately", pg.locator('#chips-cat button[data-singer="許富凱"]').is_visible() and not pg.locator('#chips-cat button[data-singer="Adele"]').count())
    for query, artist in [("Crowd Lu", "盧廣仲"), ("831", "八三夭"), ("盧廣仲", "盧廣仲"), ("stray kids", "Stray Kids"), ("coco", "李玟"), ("elva", "蕭亞軒"), ("Phil Chang", "張宇"), ("Sam Lee", "李聖傑")]:
        pg.fill("#singer-search", query)
        check(f"home: singer search finds {artist} with {query}", pg.locator(f'#chips-cat button[data-singer="{artist}"]').first.is_visible() and pg.evaluate("document.activeElement.id") == 'singer-search')
    pg.fill("#singer-search", "coco")
    check("home: searching 李玟 shows her two groups in tab order", pg.locator("#chips-cat .singer-results").all_inner_texts() == ["華語", "西洋"] and pg.locator('#chips-cat button[data-singer="李玟"]').count() == 2)
    pg.fill("#singer-search", "no such artist")
    check("home: search shows an empty state", "找不到" in pg.inner_text("#chips-cat"))
    pg.fill("#singer-search", "")
    mayday = pg.locator('#chips-cat button[data-singer="五月天"]')
    mayday.click()
    mayday_count = mayday.locator("small").inner_text()
    pg.click('#chips-cat button[data-singer-region="zh"]')
    check("home: 五月天 is one selection and has the same full catalogue in both groups", mayday.locator("small").inner_text() == mayday_count and "on" in mayday.get_attribute("class").split() and pg.evaluate("__erg.settings.singers") == ["五月天"])
    check("home: summary names the singer", "五月天" in pg.inner_text("#pick-sum") and "周杰倫" not in pg.inner_text("#pick-sum"), pg.inner_text("#pick-sum"))
    pg.reload(); pg.wait_for_selector("#home.active")
    check("home: choice and open fold are remembered", pg.locator("#tabs-by button.on").inner_text() == "依歌手" and pg.locator("#chips-cat button[data-singer].on").all_inner_texts()[0].startswith("五月天") and pg.locator("#seg-diff").is_visible())
    pg.click('#chips-cat button[data-singer="周杰倫"]'); pg.click('#chips-cat button[data-singer="五月天"]')

    # ================= PLAYING A SINGER =================
    # every singer on the line counts, not just the first: 〈畫沙〉 is 袁詠琳、周杰倫
    jay = {f[0].split("/")[0] for f in (l.split("|") for l in open(sys.argv[2], encoding="utf-8") if not l.startswith("#")) if len(f) > 2 and "周杰倫" in f[1].split("、")}
    pg.click("#btn-start"); pg.wait_for_selector("#game.active")
    bad = []
    for r in range(3):
        ready(pg); close_modal(pg); ready(pg)
        pg.tap("#record"); pg.wait_for_selector("#options:not(.locked)", timeout=8000)
        opts = pg.locator("#options .opt .t").all_inner_texts()
        bad += [t for t in opts if t not in jay]
        pg.locator("#options .opt").first.tap(); pg.wait_for_selector("#btn-next:not([hidden])")
        if r < 2: pg.click("#btn-next")
    check("game: a 周杰倫 game asks and offers only 周杰倫 songs", not bad, bad[:5])
    pg.click("#btn-quit"); pg.click("#modal-actions button.primary"); pg.wait_for_selector("#result.active, #home.active")
    if pg.locator("#result.active").count():
        check("result: names the singer", "周杰倫" in pg.inner_text("#res-kicker"), pg.inner_text("#res-kicker"))
        pg.click("#btn-home"); pg.wait_for_selector("#home.active")

    # ================= PLAYING NURSERY SONGS =================
    pg.click('#tabs-by button[data-by="theme"]')
    themes = pg.evaluate("__erg.THEMES.map(t => t[0])")
    for k in themes:
        if (k == "kids") != ("on" in (pg.get_attribute(f'#chips-cat button[data-theme="{k}"]', "class") or "")): theme(pg, k)
    for k in [t for t in themes if t != "kids"]:
        if "on" in (pg.get_attribute(f'#chips-cat button[data-theme="{k}"]', "class") or ""): theme(pg, k)
    check("home: kids only", pg.locator("#chips-cat button.on").count() == 1 and "YOYO 兒歌" in pg.inner_text("#pick-sum"), pg.inner_text("#pick-sum"))
    kids = {x["title"] for x in bank if x["year"] == 0} | {"Baby Shark", "パプリカ", "ドラえもんのうた"}
    pg.click("#btn-start"); pg.wait_for_selector("#game.active")
    ready(pg); close_modal(pg); ready(pg)
    pg.tap("#record"); pg.wait_for_selector("#options:not(.locked)", timeout=8000)
    opts = pg.locator("#options .opt .t").all_inner_texts()
    kid_titles = set(pg.evaluate("__erg.BANK.filter(s => s.kids).map(s => s.title)"))
    check("game: a nursery-song game offers only nursery songs", all(t in kid_titles for t in opts), opts)
    pg.locator("#options .opt").first.tap(); pg.wait_for_selector("#btn-next:not([hidden])")
    meta = pg.inner_text("#rv-meta")
    check("game: a nursery song shows 童謠 or its year", "童謠" in meta or re.search(r"\d{4}", meta), meta)
    c.close()
    b.close()

fails = [r for r in results if not r[1]]
print(f"\n{len(results) - len(fails)}/{len(results)} checks passed")
for f in fails: print("FAILED:", f[0], f[2])
print("page errors:", errors or "none")
