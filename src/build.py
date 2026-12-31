#!/usr/bin/env python3
"""Inject the song bank, a T->S char map and artist aliases into the game template."""
import json, os, re, sys, unicodedata, opencc

ALIASES = {
    "炎亞綸": ["Aaron Yan"], "魏如萱": ["Waa Wei", "娃娃魏如萱"], "許慧欣": ["Evonne Hsu"], "家家": ["JiaJia", "紀家盈"], "白安": ["Ann Bai"], "持修": ["Chih Siou"],
    "朱俐靜": ["Miu Chu"], "鼓鼓": ["GBOYSWAG", "呂思緯"], "魏嘉瑩": ["Arrow Wei"], "旺福": ["Won Fu"], "詹雅雯": ["Chan Ya-Wen"], "倉木麻衣": ["Mai Kuraki"],
    "ONE OK ROCK": ["ワンオクロック", "ワンオク"], "MAMAMOO": ["마마무"], "ZEROBASEONE": ["제로베이스원", "ZB1"], "One Direction": ["1D", "1世代"],
    "信": ["Shin", "蘇見信", "Su Chien Hsin"],
    "冰球樂團": ["icyball", "icyball 冰球樂團"],
    "鄧麗欣": ["Stephy Tang"],
    "吳若希": ["Jinny Ng"],
    "連詩雅": ["Shiga Lin"],
    "陳蕾": ["Panther Chan"],
    "西野カナ": ["Kana Nishino", "西野加奈"],
    "Ariana Grande": ["亞莉安娜格蘭德", "亞莉安娜", "Ariana"],
    "張天賦": ["MC 張天賦", "MC Cheung"], "姜濤": ["Keung To"], "林家謙": ["Terence Lam"], "衛蘭": ["Janice Vidal", "Janice M. Vidal"], "薛凱琪": ["Fiona Sit"],
    "林峯": ["Raymond Lam"], "吳雨霏": ["Kary Ng"], "方力申": ["Alex Fong"], "周柏豪": ["Pakho Chau"], "鄭融": ["Stephanie Cheng"], "張智霖": ["Chilam Cheung"],
    "許秋怡": [], "鄭欣宜": ["Joyce Cheng"],
    "鄭伊健": ["Ekin Cheng"], "袁鳳瑛": ["Sandy Yuen"],
    "反町隆史": ["Takashi Sorimachi"], "奥華子": ["Hanako Oku"], "坂本真綾": ["Maaya Sakamoto"], "小松未歩": ["Miho Komatsu"], "馬渡松子": ["Matsuko Mawatari"],
    "橋本潮": ["Ushio Hashimoto"], "いとうかなこ": ["Kanako Itou"], "グミ": ["Gumi"], "落日飛車": ["Sunset Rollercoaster"], "好樂團": ["GoodBand"],
    "康士坦的變化球": ["KST"],
    "小宇": ["宋念宇", "Xiao Yu"], "嚴爵": ["Yen-j"], "藍又時": ["Shadya Lan"], "王藍茵": ["Tangerine Wong"], "元若藍": ["Yuan Ruo Lan"],
    "許紹洋": ["Ambrose Hsu"], "方雅賢": ["Fang Ya Xian"], "183 Club": ["183club", "喬傑立巨星"], "K ONE": ["KONE"],
    "新寶島康樂隊": ["陳昇", "黃連煜"], "白鳥英美子": ["Emiko Shiratori"], "林芯儀": ["Shennio Lin"], "岑寧兒": ["Yoyo Sham"],
    "久石譲": ["Joe Hisaishi", "久石让"], "大野克夫": ["Katsuo Ono"], "伊福部昭": ["Akira Ifukube"],
    "梅林茂": ["Shigeru Umebayashi"], "譚盾": ["Tan Dun", "谭盾"],
    "ポルノグラフィティ": ["Porno Graffitti"], "神聖かまってちゃん": ["Shinsei Kamattechan"], "松本梨香": ["Rica Matsumoto"],
    "荒井由実": ["Yumi Arai"], "藤岡藤巻と大橋のぞみ": ["藤岡藤巻", "Fujioka Fujimaki"], "本名陽子": ["Yoko Honna"], "倍賞千恵子": ["Chieko Baisho"], "米良美一": ["Yoshikazu Mera"],
    "緑黄色社会": ["Ryokuoushoku Shakai"], "小野正利": ["Masatoshi Ono"], "桜高軽音部": ["放課後ティータイム", "Ho-kago Tea Time"], "のはらしんのすけ": ["野原しんのすけ", "矢島晶子"],
    "鈴木このみ": ["Konomi Suzuki"],
    "(G)I-DLE": ["i-dle", "여자아이들"], "The Black Eyed Peas": ["Black Eyed Peas"],
    "頑童MJ116": ["MJ116"], "Ella": ["陳嘉樺", "Ella陳嘉樺"], "草屯囝仔": ["Tsao Tun Kids"], "屁孩Ryan": ["屁孩 Ryan"], "大支": ["Dwagie"], "蛋堡": ["Soft Lipa"], "Marz23": [], "黃路梓茵": ["LuLu", "LULU黃路梓茵"], "徐若瑄": ["Vivian Hsu"], "宋岳庭": [], "兄弟本色": ["G.U.T.S."], "李英宏": [], "葉振棠": ["Michael Ip"],
    "Encanto Cast": ["Encanto - Cast", "Carolina Gaitán"], "Chen": ["첸", "CHEN"], "Davichi": ["다비치"], "K.Will": ["케이윌"],
    "Gummy": ["거미"], "Ailee": ["에일리"], "Soyou": ["소유"], "Heize": ["헤이즈"], "Taeyeon": ["TAEYEON", "태연"],
    "MeloMance": ["멜로망스"], "LYn": ["린"], "T-Max": ["티맥스"], "Lee Juck": ["이적"], "Cho Jung-seok": ["조정석"], "Hyun Bin": ["현빈", "玄彬"],
    "楊臣剛": ["Yang Chengang"], "曾沛慈": ["Pets Tseng"], "王艷薇": ["Evangeline Wong", "Evangeline"],
    "洪佩瑜": ["Pei-Yu Hung", "Hung Pei-Yu"], "宇宙人": ["Cosmos People"],
    "柳爽": ["Liu Shuang"], "音闕詩聽": ["Yinque Shiting"], "趙方婧": ["Zhao Fangjing"], "馬良": ["Ma Liang"], "溫奕心": ["Wen Yixin"],
    "BY2": ["By2"], "曹雅雯": ["Tsao Ya-Wen", "Ya-Wen Tsao"], "蔡佳麟": ["Tsai Chia-Lin"], "郭婷筠": ["Kuo Ting-Yun"], "十明": ["Toaka"], "平野綾": ["Aya Hirano", "涼宮ハルヒ"],
    "影山ヒロノブ": ["Hironobu Kageyama"], "きただにひろし": ["Hiroshi Kitadani"], "秦基博": ["Motohiro Hata"], "中島みゆき": ["Miyuki Nakajima"],
    "美空ひばり": ["Hibari Misora"], "千昌夫": ["Masao Sen"], "谷村新司": ["Shinji Tanimura"], "石川さゆり": ["Sayuri Ishikawa"],
    "一青窈": ["Yo Hitoto"], "福山雅治": ["Masaharu Fukuyama"], "コブクロ": ["Kobukuro"], "森山直太朗": ["Naotaro Moriyama"],
    "中山美穂": ["Miho Nakayama"], "結束バンド": ["Kessoku Band"], "東方神起": ["TVXQ!", "TVXQ", "동방신기"], "SS501": ["더블에스501"],
    "G-DRAGON": ["G-Dragon", "지드래곤"], "朴孝信": ["Park Hyo Shin", "박효신"], "V": ["뷔", "金泰亨"], "Jimin": ["지민"], "CORTIS": ["코르티스"],
    "Crush": ["크러쉬"], "Paul Kim": ["폴킴"], "Gaho": ["가호"], "SUNMI": ["선미"], "盧巧音": ["Candy Lo"], "謝安琪": ["Kay Tse"],
    "梁漢文": ["Edmond Leung"], "陳柏宇": ["Jason Chan"], "黎瑞恩": ["Rachel Lai"], "汪明荃": ["Liza Wang"], "關正傑": ["Michael Kwan"],
    "鄭少秋": ["Adam Cheng"], "盧冠廷": ["Lowell Lo"], "張天賦": ["MC Cheung Tinfu", "MC 張天賦"], "Gareth.T": ["Gareth T", "湯令山"],
    "古巨基": ["Leo Ku"], "Sérgio Mendes": ["Sergio Mendes"], "P!nk": ["Pink"], "DISH//": ["DISH"],
    "畢書盡": ["Bii"], "汪蘇瀧": ["Silence Wang"], "理想混蛋": ["Bestards"], "老王樂隊": ["Your Woman Sleep With Others"],
    "陳零九": ["Nine Chen", "九澤CP"], "顏人中": ["Yan Jen Chung"], "キタニタツヤ": ["Tatsuya Kitani"], "FIFTY FIFTY": ["피프티피프티"],
    "鄧麗君": ["Teresa Teng"], "蔡琴": ["Tsai Chin"], "費玉清": ["Fei Yu-Ching", "Yu-Ching Fei"],
    "蘇芮": ["Julie Sue"], "羅大佑": ["Lo Ta-Yu", "Lo Ta-You"], "鳳飛飛": ["Fong Fei-Fei"],
    "費翔": ["Kris Phillips", "Fei Xiang"], "齊秦": ["Chyi Chin"], "王傑": ["Dave Wang"],
    "張雨生": ["Tom Chang"], "陳淑樺": ["Sarah Chen"], "姜育恆": ["Chiang Yu-Heng"],
    "童安格": ["Angus Tung"], "潘美辰": ["Pan Mei-Chen"], "小虎隊": ["Little Tigers"],
    "趙傳": ["Chao Chuan"], "黃鶯鶯": ["Tracy Huang"], "庾澄慶": ["Harlem Yu"],
    "黃品源": ["Huang Pin-Yuan"], "郭富城": ["Aaron Kwok"], "葉蒨文": ["Sally Yeh"],
    "黎明": ["Leon Lai"], "周華健": ["Wakin Chau", "Emil Chau"], "劉德華": ["Andy Lau"],
    "鄭智化": ["Cheng Chih-Hua", "Zheng Zhihua"], "陳昇": ["Bobby Chen"], "李宗盛": ["Jonathan Lee"],
    "孟庭葦": ["Meng Ting-Wei", "Mavis Meng"], "黃安": ["Huang An"], "張學友": ["Jacky Cheung"],
    "張信哲": ["Jeff Chang"], "劉嘉玲": ["Carina Lau"], "張宇": ["Phil Chang"], "那英": ["Na Ying"], "辛曉琪": ["Winnie Hsin"],
    "萬芳": ["Wan Fang"], "伍佰": ["Wu Bai", "伍佰 & China Blue", "Wu Bai & China Blue"], "王菲": ["Faye Wong"], "陳奕迅": ["Eason Chan"],
    "許茹芸": ["Valen Hsu"], "許美靜": ["Mavis Hee"], "熊天平": ["Xiong Tianping"],
    "任賢齊": ["Richie Jen", "Richie Ren"], "張惠妹": ["A-Mei", "aMEI"], "陶喆": ["David Tao"],
    "張震嶽": ["A-Yue", "Chang Chen-Yue"], "蔡健雅": ["Tanya Chua"], "莫文蔚": ["Karen Mok"],
    "李翊君": ["Li Yi-Jun"], "劉若英": ["Rene Liu"], "江美琪": ["Maggie Chiang"],
    "五月天": ["Mayday"], "朴樹": ["Pu Shu"], "林憶蓮": ["Sandy Lam"], "周傳雄": ["Steve Chou"],
    "迪克牛仔": ["Dick Cowboy"], "蕭亞軒": ["Elva Hsiao"], "李玟": ["CoCo Lee"],
    "孫燕姿": ["Stefanie Sun"], "梁靜茹": ["Fish Leong"], "周杰倫": ["Jay Chou"],
    "光良": ["Michael Wong"], "王力宏": ["Leehom Wang", "Wang Leehom"], "S.H.E": ["SHE"],
    "信樂團": ["Shin Band"], "戴佩妮": ["Penny Tai"], "李聖傑": ["Sam Lee"], "蔡依林": ["Jolin Tsai"],
    "范瑋琪": ["Christine Fan"], "林俊傑": ["JJ Lin"], "陳綺貞": ["Cheer Chen"],
    "張韶涵": ["Angela Chang"], "王心凌": ["Cyndi Wang"], "潘瑋柏": ["Will Pan"],
    "飛兒樂團": ["F.I.R."], "弦子": ["Xian Zi"], "楊丞琳": ["Rainie Yang"], "蕭煌奇": ["Ricky Hsiao"],
    "蘇打綠": ["Sodagreen"], "張懸": ["Deserts Chang"], "楊培安": ["Roger Yang"],
    "羅志祥": ["Show Lo"], "盧廣仲": ["Crowd Lu"], "楊宗緯": ["Aska Yang"], "林宥嘉": ["Yoga Lin"],
    "蕭敬騰": ["Jam Hsiao"], "黃小琥": ["Tiger Huang"], "徐佳瑩": ["LaLa Hsu"], "汪峰": ["Wang Feng"],
    "田馥甄": ["Hebe Tien"], "曲婉婷": ["Wanting"], "鄧紫棋": ["G.E.M.", "GEM"],
    "宋冬野": ["Song Dongye"], "薛之謙": ["Joker Xue"], "周興哲": ["Eric Chou"], "趙雷": ["Zhao Lei"],
    "毛不易": ["Mao Buyi"], "李榮浩": ["Li Ronghao", "Ronghao Li"], "告五人": ["Accusefive"],
    "齊豫": ["Chyi Yu"], "李建復": ["Lee Chien-Fu"], "崔健": ["Cui Jian"], "草蜢": ["Grasshopper"],
    "高勝美": ["Gao Sheng-Mei"], "毛寧": ["Mao Ning"], "李春波": ["Li Chunbo"], "邰正宵": ["Samuel Tai"],
    "趙詠華": ["Cyndi Chaw"], "老狼": ["Lao Lang"], "鄭鈞": ["Zheng Jun"], "范曉萱": ["Mavis Fan"],
    "動力火車": ["Power Station"], "林曉培": ["Shino Lin"], "溫嵐": ["Landy Wen", "温嵐"], "許巍": ["Xu Wei"],
    "龐龍": ["Pang Long"], "刀郎": ["Dao Lang"], "黃義達": ["Huang Yi-Da"], "金莎": ["Kym"],
    "郭靜": ["Claire Kuo"], "張芸京": ["Jing Chang"], "鳳凰傳奇": ["Phoenix Legend"], "筷子兄弟": ["Chopstick Brothers"],
    "魏如昀": ["Queen Wei"], "馬頔": ["Ma Di"], "謝和弦": ["R-Chord"], "李佳薇": ["Jess Lee"],
    "周湯豪": ["Nick Chou", "NICKTHEREAL"], "張碧晨": ["Zhang Bichen"], "周深": ["Zhou Shen", "Charlie Zhou Shen"], "大壯": ["Da Zhuang"], "八三夭": ["831"],
    # 台語
    "葉啟田": ["Yeh Chi-Tien"], "沈文程": ["Shen Wen-Cheng"], "文夏": ["Wen Hsia"], "陳小雲": ["Chen Hsiao-Yun"],
    "江蕙": ["Jody Chiang"], "蔡秋鳳": ["Tsai Chiu-Feng"], "陳雷": ["Chen Lei"], "林強": ["Lim Giong"],
    "張秀卿": ["Chang Hsiu-Ching"], "陳盈潔": ["Chen Ying-Chieh"], "黃妃": ["Huang Fei"], "謝金燕": ["Jeannie Hsieh"],
    "茄子蛋": ["EggPlantEgg"], "洪榮宏": ["Hung Jung-Hung"], "吳淑敏": ["Wu Shu-Min"], "施文彬": ["Shih Wen-Pin"],
    "蔡小虎": ["Tsai Hsiao-Hu"], "王識賢": ["Wang Shih-Hsien"], "金門王": ["Kinmen Wang"], "李炳輝": ["Li Ping-Hui"],
    "阿密特": ["A-MIT", "張惠妹", "aMEI"], "翁立友": ["Weng Li-You"], "滅火器": ["Fire EX."], "珂拉琪": ["Collage"],
    "陳芬蘭": ["Chen Fen-Lan"], "洪一峰": ["Hong Yi-Feng"],
    "黃乙玲": ["Huang Yee-Ling", "Huang Yi-Ling"], "阿杜": ["A-Do", "A Do"], "孫淑媚": ["Sun Shu-Mei"],
    "李千娜": ["Lee Chien-Na", "李千那"], "玖壹壹": ["Nine One One", "911"], "許富凱": ["Hsu Fu-Kai"], "盧廣仲": ["Crowd Lu"],
    "曾瑋中": ["Tseng Wei-Chung"], "邱軍": ["Chiu Chun"], "黃奇斌": ["Huang Chi-Pin", "阿斌"],
    "伍思凱": ["Sky Wu"], "南拳媽媽": ["Nan Quan Mama"], "吳克群": ["Kenji Wu"], "吳宗憲": ["Jacky Wu"],
    "張國榮": ["Leslie Cheung"], "張棟樑": ["Nicholas Teo", "Nicholas 張棟樑"], "張艾嘉": ["Sylvia Chang"], "彭佳慧": ["Julia Peng"],
    "徐懷鈺": ["Yuki Hsu"], "方大同": ["Khalil Fong"], "曹格": ["Gary Chaw"], "李健": ["Li Jian"],
    "林志炫": ["Terry Lin"], "梁詠琪": ["Gigi Leung"], "梅艷芳": ["Anita Mui"], "無印良品": ["Michael & Victor"],
    "熱狗": ["MC HotDog", "MC Hot Dog"], "胡夏": ["Hu Xia"], "范逸臣": ["Van Fan"], "草東沒有派對": ["No Party For Cao Dong"],
    "蔡旻佑": ["Evan Yo"], "陳勢安": ["Andrew Tan"], "陳慧琳": ["Kelly Chen"], "陳華": ["Chen Hua"],
    "黃大煒": ["David Huang"], "黃舒駿": ["Huang Shu-Chun"],
    "尤雅": ["You Ya"], "劉文正": ["Liu Wen-Cheng", "Steven Liu"], "王夢麟": ["Wang Meng-Lin"], "鄭怡": ["Cheng Yi"],
    "王芷蕾": ["Wang Chih-Lei"], "崔健": ["Cui Jian"], "甄妮": ["Jenny Tseng"], "潘越雲": ["Pan Yueh-Yun"],
    "張清芳": ["Stella Chang"], "薛岳": [], "林志穎": ["Jimmy Lin"], "張洪量": ["Chang Hung-Liang"], "毛寧": ["Mao Ning"],
    "老狼": ["Lao Lang"], "裘海正": ["Chiu Hai-Cheng"], "巫啟賢": ["Eric Moo"], "張衛健": ["Dicky Cheung"],
    "蘇慧倫": ["Tarcy Su"], "蘇永康": ["William So"], "周蕙": ["Where Chou"], "謝霆鋒": ["Nicholas Tse"],
    "阿桑": ["A-Sun"], "胡彥斌": ["Tiger Hu"], "林依晨": ["Ariel Lin"], "陳小春": ["Jordan Chan"],
    "容祖兒": ["Joey Yung"], "蔡淳佳": ["Joi Chua"], "李玖哲": ["Nicky Lee"], "戴愛玲": ["Princess Ai"],
    "黃義達": ["Huang Yi-Da"], "飛輪海": ["Fahrenheit"], "丁噹": ["Della"], "張靚穎": ["Jane Zhang"],
    "黃鴻升": ["Alien Huang"], "李佳薇": ["Jess Lee"], "逃跑計劃": ["Escape Plan"], "王錚亮": ["Wang Zhengliang"],
    "馬頔": ["Ma Di"],
    "黃明志": ["Namewee"], "大壯": ["Da Zhuang"], "小潘潘": ["Xiao Pan Pan"], "小峰峰": ["Xiao Feng Feng"],
    "任然": ["Ren Ran"], "夢然": ["Miya"], "吳青峰": ["Qing Feng Wu", "青峰"], "陳雪凝": ["Chen Xue Ning"],
    "阿冗": ["A Rong"], "高爾宣": ["OSN", "高爾宣 OSN"], "瘦子E.SO": ["E.SO", "瘦子"], "許光漢": ["Greg Hsu"],
    "艾怡良": ["Eve Ai"], "張遠": ["Zhang Yuan"], "小阿七": ["Xiao A Qi"], "詹雯婷": ["Faye"],
    "孫盛希": ["Shi Shi"], "理想混蛋": ["Bestards"], "承桓": ["Cheng Huan"], "菲道爾": ["Firdhaus"],
    "大穎": ["DIOR 大穎", "DIOR"], "盧盧快閉嘴": ["LuLu"], "王宇宙Leto": ["Leto", "王宇宙"], "喬浚丞": ["Chiao Chun-Cheng"],
    "派偉俊": ["Patrick Brasca"], "李浩瑋": ["Howard Lee"], "邱鋒澤": ["Feng Ze"], "艾薇": ["Ivy"],
    "JOYCE就以斯": ["JOYCE", "就以斯"], "美秀集團": ["Amazing Show"], "LBI利比": ["LBI", "利比"], "于冬然": ["Yu Dong Ran"],
    "羽泉": ["Yu Quan"], "楊乃文": ["Naiwen Yang"], "水木年華": ["Shui Mu Nian Hua"], "可米小子": ["Comic Boyz"],
    "許巍": ["Xu Wei"], "楊坤": ["Yang Kun"], "林凡": ["Freya Lim"], "梁文音": ["Rachel Liang"], "許嵩": ["Vae Xu", "Vae"],
    "張杰": ["Jason Zhang"], "華晨宇": ["Hua Chenyu"], "郁可唯": ["Yisa Yu"], "金玟岐": ["Jin Wen Qi"], "黃霄雲": ["Huang Xiaoyun"],
    "于文文": ["Kelly Yu"], "井朧": ["Jing Long"], "余天": ["Yu Tian"], "劉佳慧": ["Liu Chia-Hui"], "劉歡": ["Liu Huan"],
    "劉福助": ["Liu Fu-Chu"], "吳奇隆": ["Nicky Wu"], "周筆暢": ["Bibi Zhou"], "品冠": ["Victor Wong"], "唐朝": ["Tang Dynasty"],
    "唐磊": ["Tang Lei"], "姚蘇蓉": ["Yao Su-Rong"], "孫悅": ["Sun Yue"], "孫楠": ["Sun Nan"], "寶石Gem": ["GEM", "寶石"],
    "屠洪剛": ["Tu Honggang"], "張含韻": ["Zhang Hanyun"], "徐曉菁": ["Hsu Hsiao-Ching"], "李娜": ["Li Na"], "李宇春": ["Chris Lee"],
    "李玉剛": ["Li Yugang"], "楊芳儀": ["Yang Fang-Yi"], "楊鈺瑩": ["Yang Yuying"], "江淑娜": ["Chiang Shu-Na"], "汪蘇瀧": ["Silence Wang"],
    "海來阿木": ["Hailai Amu"], "游鴻明": ["Chris Yu"], "潘安邦": ["Pan An-Bang"], "王強": ["Wang Qiang"], "王貳浪": ["Wang Er Lang"],
    "王靖雯": ["Wang Jingwen"], "王馨平": ["Linda Wong"], "田震": ["Tian Zhen"], "胡歌": ["Hu Ge"], "艾辰": ["Ai Chen"],
    "葉佳修": ["Yeh Chia-Hsiu"], "董事長樂團": ["The Chairman"], "蘇運瑩": ["Su Yunying"], "袁婭維": ["Tia Ray"], "謝雷": ["Hsieh Lei"],
    "趙薇": ["Vicki Zhao"], "郭金發": ["Kuo Chin-Fa"], "金智娟": ["娃娃", "Wawa"], "銀霞": ["Yin Hsia"], "阿吉仔": ["A-Ji-A"],
    "陳一郎": ["Chen I-Lang"], "陳明章": ["Chen Ming-Chang"], "陳曉東": ["Daniel Chan"], "陳紅": ["Chen Hong"], "陶晶瑩": ["Matilda Tao"],
    "隔壁老樊": ["Ge Bi Lao Fan"], "韓紅": ["Han Hong"], "騰格爾": ["Tengger"], "高慧君": ["Kao Hui-Chun"], "高楓": ["Gao Feng"],
    "黃一飛": ["Huang Yi-Fei"], "黃西田": ["Huang Hsi-Tien"], "黑豹": ["Black Panther"],
    "許冠傑": ["Sam Hui"], "羅文": ["Roman Tam"], "葉麗儀": ["Frances Yip"], "陳百強": ["Danny Chan"], "譚詠麟": ["Alan Tam"],
    "徐小鳳": ["Paula Tsui"], "林子祥": ["George Lam"], "李克勤": ["Hacken Lee"], "陳慧嫻": ["Priscilla Chan"], "草蜢": ["Grasshopper"],
    "葉蒨文": ["Sally Yeh"], "關淑怡": ["Shirley Kwan"], "劉德華": ["Andy Lau"], "黎明": ["Leon Lai"], "周慧敏": ["Vivian Chow"],
    "郭富城": ["Aaron Kwok"], "楊千嬅": ["Miriam Yeung"], "鄭秀文": ["Sammi Cheng"], "容祖兒": ["Joey Yung"], "鄭中基": ["Ronald Cheng"],
    "側田": ["Justin Lo"], "張敬軒": ["Hins Cheung"], "李泳知": ["Lee Young Ji", "이영지"], "サザンオールスターズ": ["Southern All Stars"],
    "松任谷由実": ["Yumi Matsutoya"], "和田光司": ["Koji Wada"], "星野源": ["Gen Hoshino"], "ゆず": ["Yuzu"], "レミオロメン": ["Remioromen"],
    "ヨルシカ": ["Yorushika"], "凛として時雨": ["Ling tosite sigure"], "TK from 凛として時雨": ["TK"],
    # 韓語
    "少女時代": ["Girls' Generation", "SNSD", "소녀시대"], "Super Junior": ["슈퍼주니어"], "BIGBANG": ["Big Bang", "빅뱅"],
    "Wonder Girls": ["원더걸스"], "KARA": ["카라"], "T-ara": ["티아라"], "2NE1": ["투애니원"], "IU": ["아이유"],
    "PSY": ["싸이"], "EXO": ["엑소", "EXO-K"], "TWICE": ["트와이스"], "Chanyeol": ["CHANYEOL", "찬열"], "Punch": ["펀치"],
    "Yoon Mi-rae": ["윤미래", "Yoonmirae"], "BTS": ["방탄소년단", "防彈少年團"], "BLACKPINK": ["블랙핑크"],
    "Red Velvet": ["레드벨벳"], "aespa": ["에스파"], "NewJeans": ["뉴진스"], "IVE": ["아이브"],
    "LE SSERAFIM": ["르세라핌"], "Jung Kook": ["정국", "Jungkook"], "ROSÉ": ["Rose", "로제"],
    "SEVENTEEN": ["세븐틴"], "SE7EN": ["세븐"], "Stray Kids": ["스트레이 키즈"], "ENHYPEN": ["엔하이픈"],
    "TOMORROW X TOGETHER": ["TXT", "투모로우바이투게더"], "NCT DREAM": ["엔시티 드림"], "NCT 127": ["엔시티 127"],
    "RIIZE": ["라이즈"], "ATEEZ": ["에이티즈"], "ITZY": ["있지"], "GFRIEND": ["여자친구"], "Apink": ["에이핑크"],
    "IZ*ONE": ["아이즈원"], "STAYC": ["스테이씨"], "NMIXX": ["엔믹스"], "BABYMONSTER": ["베이비몬스터"], "SISTAR": ["씨스타"],
    "INFINITE": ["인피니트"], "BTOB": ["비투비"], "PENTAGON": ["펜타곤"], "WINNER": ["위너"],
    "KISS OF LIFE": ["키스오브라이프"], "j-hope": ["제이홉"],
    "PLAVE": ["플레이브", "プレイブ"], "TWS": ["투어스"], "MONSTA X": ["몬스타엑스"], "GOT7": ["갓세븐"], "TREASURE": ["트레저"], "Perfume": [],
    "BOYNEXTDOOR": ["보이넥스트도어"], "Hearts2Hearts": ["하츠투하츠"], "KiiiKiii": ["키키"], "AKMU": ["악뮤", "樂童音樂家"],
    "Lee Hyori": ["이효리", "李孝利"], "Brave Girls": ["브레이브걸스"], "OH MY GIRL": ["오마이걸"], "I.O.I": ["아이오아이"], "SHAUN": ["숀"],
    "袁詠琳": ["Cindy Yen"], "鍾鎮濤": ["Kenny Bee"], "王彩樺": [],
    "郭桂彬": ["Kuo Kuei-Pin"], "龍千玉": ["Lung Chien-Yu"], "袁小迪": ["Yuan Hsiao-Di"], "郭忠祐": ["Guo Chung-You"],
    "楊乃文": ["Faith Yang"], "華晨宇": ["Hua Chenyu"], "拍謝少年": ["Sorry Youth"], "百合花": ["Lilium"], "鄭宜農": ["Enno Cheng"],
    "サカナクション": ["sakanaction"], "山崎まさよし": ["Masayoshi Yamazaki"],
    # 日語
    "坂本九": ["Kyu Sakamoto"], "竹内まりや": ["Mariya Takeuchi", "竹內瑪利亞"], "X JAPAN": [], "小田和正": ["Kazumasa Oda"],
    "ZARD": [], "DREAMS COME TRUE": [], "高橋洋子": ["Yoko Takahashi"], "スピッツ": ["Spitz"],
    "久保田利伸": ["Toshinobu Kubota"], "安室奈美恵": ["Namie Amuro"], "Kiroro": [], "宇多田ヒカル": ["Hikaru Utada", "Utada Hikaru"],
    "椎名林檎": ["Sheena Ringo", "Ringo Sheena"], "浜崎あゆみ": ["Ayumi Hamasaki"], "夏川りみ": ["Rimi Natsukawa"],
    "中島美嘉": ["Mika Nakashima"], "大塚愛": ["Ai Otsuka"], "平井堅": ["Ken Hirai"], "嵐": ["ARASHI"],
    "GReeeeN": [], "いきものがかり": ["Ikimonogakari"], "RADWIMPS": [], "米津玄師": ["Kenshi Yonezu"],
    "あいみょん": ["Aimyon"], "YOASOBI": [], "LiSA": [], "Official髭男dism": ["Official HIGE DANdism", "Official鬍子男dism"], "King Gnu": [],
    "Ado": [], "優里": ["Yuuri"], "藤井風": ["Fujii Kaze"], "Aimer": [], "Creepy Nuts": [],
    "韋禮安": ["WeiBird"], "YOYO家族藝人": ["YOYO家族", "YOYO Family"], "朱主愛": [], "湯寶如": [], "陳柏霖": ["Bolin Chen"], "Auliʻi Cravalho": ["Auli'i Cravalho"], "大杉久美子": ["Kumiko Osugi"], "井上あずみ": ["Azumi Inoue"], "木村弓": ["Yumi Kimura"],
    "つじあやの": ["Ayano Tsuji"], "岩崎良美": ["Yoshimi Iwasaki"], "高橋洋樹": ["Hiroki Takahashi"], "田村直美": ["Naomi Tamura"],
    "光GENJI": ["Hikaru Genji"], "ドリーミング": ["Dreaming"], "クリスタルキング": ["Crystal King"], "B.B.クィーンズ": ["B.B.Queens"],
    "Agust D": ["SUGA", "어거스트 디"], "Jay Park": ["박재범", "朴宰範"], "Epik High": ["에픽하이"], "DAY6": ["데이식스"], "優客李林": ["Ukulele"], "F4": [], "Tank": ["TANK 呂建忠", "呂建忠", "呂建中"], "A-Lin": [],
    "Baek Yerin": ["Yerin Baek"],
    "Kim Bum Soo": ["金范秀"],
    "Sung Si Kyung": ["成始璄"],
    "Baek Z Young": ["白智榮"],
    "Huh Gak": ["許閣"],
    "Kim Soo Hyun": ["金秀賢"],
    "Yoon Mi-rae": ["윤미래", "Yoonmirae", "尹美萊"],
    "Hyolyn": ["孝琳"],
    "Henry": ["劉憲華"],
    "SUZY": ["秀智"],
    "Park Boram": ["朴寶藍"],
    "Jung Seung Hwan": ["鄭承煥"],
    "Seo In Guk": ["徐仁國"],
    "KYUHYUN": ["圭賢"],
    "YONGZOO": ["容燚"],
    "CHA EUN-WOO": ["차은우"],
    "DOKYEOM": ["도겸"],
    "JIHYO": ["樸志效"],
    "YESUNG": ["藝聲"],
    "SUEMITSU & THE SUEMITH": ["末光篤"],
    "サンボマスター": ["Sambomaster"],
    "ORANGE RANGE": ["橘子新樂團"],
    "ヒグチアイ": ["Ai Higuchi"],
    "崎山蒼志": ["Soushi Sakiyama"],
    "女王蜂": ["QUEEN BEE"],
    "いきものがかり": ["Ikimonogakari", "生物股長"],
    "ASIAN KUNG-FU GENERATION": ["亞細亞功夫世代"],
    "シド": ["Sid"],
    "福原美穂": ["福原美穗"],
    "CHEMISTRY": ["化學超男子"],
    "スキマスイッチ": ["Sukimaswitch"],
    "藍井エイル": ["藍井艾露"],
    "Kalafina": ["華麗菲娜"],
    "多田葵": ["Aoi Tada"],
    "7!!": ["seven oops"],
    "コアラモード.": ["COALAMODE."],
    "ポルノグラフィティ": ["Porno Graffitti", "色情塗鴉"],
    "幾田りら": ["Lilas Ikuta"],
    "アイナ・ジ・エンド": ["Aina The End"],
    "ずっと真夜中でいいのに。": ["ZUTOMAYO"],
    "鈴木このみ": ["Konomi Suzuki", "Suzuki Konomi"],
    "茅原実里": ["Minori Chihara"],
    "スピラ・スピカ": ["Spira Spica"],
    "あかせあかり": ["Akaseakari"],
    "上々颱風": ["SHANG SHANG TYPHOON"],
    "セシル・コルベル": ["Cécile Corbel"],
    "Whitney Houston": ["惠妮休斯頓"],
    "Keira Knightley": ["綺拉·奈特莉"],
    "Emma Stone": ["艾瑪·史東"],
    "Hugh Jackman": ["休·傑克曼"],
    "Troy": ["特洛伊"],
    "High School Musical Cast": ["The Cast of High School Musical"],
    "Anne Hathaway": ["安‧海瑟薇"],
    "Samantha Barks": ["珊曼莎‧巴克斯"],
    "Nicole Kidman": ["妮可基嫚"],
    "Julie Andrews": ["茱麗安德魯斯"],
    "John Travolta": ["約翰·屈伏塔", "Olivia Newton-John"],
    "Celine Dion": ["Céline Dion"],
    "Mandy Moore": ["曼蒂魔兒"],
    "James Newton Howard": ["詹姆斯・紐頓・霍華"],
    "Ryan Gosling": ["雷恩·葛斯林"],
    "Cynthia Erivo": ["辛西婭·艾利沃"],
    "John Williams": ["約翰・威廉斯"],
    "Josh Groban": ["喬許・葛洛班"],
    "Dan Stevens": ["丹·史蒂文斯"],
    "Evan Rachel Wood": ["伊雯·瑞秋·伍德"],
    "Kristen Bell": ["克里斯汀·貝爾"],
    "Jeremy Irons": ["傑瑞米·艾朗"],
    "The Clash": ["衝擊合唱團"],
    "Phantom Planet": ["幽靈星球合唱團"],
    "Bing Crosby": ["平克勞斯貝"],
    "Andy Williams": ["安迪威廉斯"],
}

# Bands: every song of theirs is in the 搖滾樂團 theme. Rappers: every song of theirs is in 饒舌嘻哈
# (other rap songs carry the rap tag in bank.txt).
ROCK = {x.replace("_", " ") for x in """ONE_OK_ROCK RubberBand Supper_Moment Dear_Jane 旺福 back_number 五月天 伍佰 信樂團 蘇打綠 告五人 八三夭 草東沒有派對 逃跑計劃 理想混蛋 美秀集團 老王樂隊 茄子蛋 滅火器 珂拉琪 宇宙人 飛兒樂團
Beyond 張震嶽 動力火車 The_Beatles Queen Eagles Journey Toto Survivor Guns_N'_Roses Nirvana Oasis Bon_Jovi Coldplay Linkin_Park
Imagine_Dragons OneRepublic The_Police Green_Day Radiohead The_Cranberries Goo_Goo_Dolls The_Killers Twenty_One_Pilots Walk_the_Moon
Train Maroon_5 Fool's_Garden Avril_Lavigne Bryan_Adams Plain_White_T's Sixpence_None_the_Richer Counting_Crows Glass_Animals
X_JAPAN スピッツ Mr.Children サザンオールスターズ BUMP_OF_CHICKEN B'z レミオロメン Mrs._GREEN_APPLE SEKAI_NO_OWARI SPYAIR RADWIMPS
Official髭男dism King_Gnu 10-FEET MONGOL800 WANDS BAAD FLOW KANA-BOON 結束バンド THE_BOOM TK_from_凛として時雨 ZARD SIAM_SHADE
JUDY_AND_MARY Dragon_Ash DAY6 Aerosmith Paramore Keane The_Fray THE_BLUE_HEARTS サカナクション 拍謝少年 百合花""".split()}
INDIE = {x.replace("_", " ") for x in """冰球樂團 告五人 草東沒有派對 理想混蛋 美秀集團 老王樂隊 茄子蛋 滅火器 珂拉琪 宇宙人 1976 落日飛車 deca_joins
好樂團 康士坦的變化球 拍謝少年 百合花""".split()}
RAP = {x.replace("_", " ") for x in """熱狗 Eminem Coolio MC_Hammer Vanilla_Ice 50_Cent OutKast Nelly Kanye_West Jay-Z Drake Kendrick_Lamar Travis_Scott
Macklemore Nicki_Minaj Cardi_B Lil_Wayne B.o.B Flo_Rida 2Pac Dr._Dre Snoop_Dogg Kris_Kross Lil_Nas_X Juice_WRLD Wiz_Khalifa
Epik_High ZICO Jay_Park Agust_D RIP_SLYME KICK_THE_CAN_CREW Creepy_Nuts 頑童MJ116 宋岳庭 兄弟本色 李英宏 玖壹壹 草屯囝仔 屁孩Ryan 大支 蛋堡 Marz23 瘦子E.SO""".split()}
# DJs and producers: every song of theirs is in 西洋電子樂 (other electronic songs carry the edm tag in bank.txt)
EDM = {x.replace("_", " ") for x in """Avicii Alan_Walker The_Chainsmokers Marshmello Martin_Garrix Kygo Zedd Calvin_Harris David_Guetta Daft_Punk
Major_Lazer DJ_Snake Swedish_House_Mafia Clean_Bandit Lost_Frequencies Darude Eiffel_65 Alice_Deejay""".split()}

# Variant forms that a plain T->S conversion does not fold together.
VARIANTS = {"裏": "里", "祕": "秘", "癡": "痴", "姊": "姐", "爲": "为", "綫": "线", "峯": "峰",
            "衆": "众", "啓": "启", "羣": "群", "臺": "台", "眞": "真", "歎": "叹", "迴": "回",
            "粧": "妆", "孃": "娘", "着": "着", "週": "周", "游": "游", "麽": "么",
            "妳": "你", "唸": "念", "範": "范", "矸": "干", "褔": "福", "埸": "场"}


def main(template, bank_path, out):
    conv = opencc.OpenCC("t2s")
    rows, cat = [], "zh"
    for l in open(bank_path, encoding="utf-8").read().splitlines():
        if not l.strip() or l.startswith("#"):
            continue
        if l.startswith("@"):
            cat = l[1:].strip()
            continue
        f = l.split("|")
        assert len(f) in (3, 4, 5), l
        t, a, y = f[:3]
        tags = set(filter(None, (f[3] if len(f) > 3 else "").split(",")))
        scheduled = {tag for tag in tags if re.fullmatch(r"(?:daily-|mandarin-before-)\d{4}-\d{2}-\d{2}", tag)}
        assert len(scheduled) <= 1 and tags - scheduled <= {"hit", "anime", "kids", "rap", "ost", "wed", "cheer", "score", "ktv", "ktv100", "sad", "grad", "party", "game", "sport", "folk", "crush", "edm", "xmas", "x", "deep", "lang-x"}, l
        src = f[4].strip() if len(f) > 4 else ""                # where the song comes from: 類型:作品
        assert not src or re.match(r"^(電影|動畫|動畫電影|偶像劇|台劇|陸劇|古裝劇|電視劇|港劇|日劇|韓劇|影集|遊戲):[^:|]+$", src), "source must be 類型:作品: " + l
        assert "score" not in tags or src, "a film melody needs its film: " + l
        if "score" in tags: tags.add("x")                       # film melodies only come up in their own theme
        names = a.split("、")
        if any(x in ROCK for x in names):
            tags.add("rock")
        if any(x in RAP for x in names):
            tags.add("rap")
        if any(x in INDIE for x in names):
            tags.add("indie")
        if any(x in EDM for x in names):
            tags.add("edm")
        int(y)
        assert int(y) > 0 or "kids" in tags, "year 0 is only for nursery songs: " + l
        rows.append("|".join([t, a, y, cat, ",".join(sorted(tags)), src]))
    seen = set()
    for l in rows:
        t, a = l.split("|")[:2]
        k = (unicodedata.normalize("NFKC", t.split("/")[0]).lower().replace(" ", ""), a)     # 戀愛ING and 戀愛ing are one song
        assert k not in seen, "listed twice: " + l
        seen.add(k)
    artists = set()
    chars = set()
    for l in rows:
        t, a, y, c, tg, src = l.split("|")
        assert c in ("zh", "tw", "en", "kr", "jp", "yue", "ot"), l
        for x in a.split("、"):
            artists.add(x)
        chars.update(t + a + src)
    missing = sorted(a for a in artists if a not in ALIASES and not a.isascii() and not all(ord(ch) < 0x250 for ch in a))
    if missing:
        print("no alias entry:", missing)
    t2s = {}
    for c in sorted(chars):
        s = conv.convert(c)
        if s != c:
            t2s[c] = s
    t2s.update(VARIANTS)
    aliases = {a: ALIASES.get(a, []) for a in sorted(artists)}
    html = open(template, encoding="utf-8").read()
    html = html.replace("/*__BANK__*/", json.dumps("\n".join(rows), ensure_ascii=False))
    html = html.replace("/*__T2S__*/", json.dumps(t2s, ensure_ascii=False))
    html = html.replace("/*__ALIASES__*/", json.dumps(aliases, ensure_ascii=False))
    # singer voice (m/f/M/F/x) for same-gender decoys; every singer in the bank must be labelled
    voice = {}
    for l in open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "singers.txt"), encoding="utf-8").read().splitlines():
        if l and not l.startswith("#"):
            name, code = l.rsplit("|", 1)
            assert code in ("m", "f", "M", "F", "x"), l
            voice[name] = code
    unlabelled = sorted(a for a in artists if a not in voice)
    assert not unlabelled, "singers.txt is missing: " + "、".join(unlabelled)
    import datetime, hashlib
    stamp = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=8))).strftime("%Y.%m.%d %H:%M")   # Taiwan time
    html = html.replace("/*__BUILD__*/", json.dumps(stamp + " · " + hashlib.sha1("\n".join(rows).encode()).hexdigest()[:6]))
    html = html.replace("/*__VOICE__*/", json.dumps({a: voice[a] for a in sorted(artists)}, ensure_ascii=False))
    chorus = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "chorus.js"), encoding="utf-8").read()
    html = html.replace("/*__CHORUS__*/", chorus)
    # QR code generator (Kazuhiko Arase, MIT license) for the share picture
    qr = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor", "qrcode.min.js"), encoding="utf-8").read()
    assert html.count("/*__QR__*/") == 1
    html = html.replace("/*__QR__*/", qr)
    battle = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "battle.js"), encoding="utf-8").read()
    assert html.count("/*__BATTLE__*/") == 1
    html = html.replace("/*__BATTLE__*/", battle)
    assert "/*__" not in html
    open(out, "w", encoding="utf-8").write(html)
    print(f"{len(rows)} songs, {len(artists)} artists, {len(t2s)} char maps -> {out} ({len(html)//1024} KB)")


if __name__ == "__main__":
    main(*sys.argv[1:4])
