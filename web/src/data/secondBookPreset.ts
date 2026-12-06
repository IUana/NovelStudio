import {
  BiblePlan,
  ChapterMeta,
  Delta,
  Entity,
  NoteItem,
  OutlinePlan,
  Thread,
  ThreadEvent,
  VersionBundle,
  WorldRule,
} from "@/types/studio";
import { replayFactsFromDeltas } from "@/lib/canonEngine";

/**
 * Built-in Book #2: 《夜雨悬灯录》
 * A cold-boiled historical mystery novel demonstrating `AWAIT_ONBOARD` (unfinished manuscript continuation + outline fusion):
 * - Chapters 1–3 are imported finalized manuscript chapters (first-person POV "我" · 大理寺录事顾长灯)
 * - Paused at `AWAIT_ONBOARD` so the user can immediately experience the Takeover Review Hub (`OnboardHub`),
 *   test natural-language targeted onboard revision (`revise_onboard`), and click "确认接管 → 开启第 4 章续写"!
 */
export function buildYeyuPreset() {
  const bible: BiblePlan = {
    title: "夜雨悬灯录",
    premise:
      "永昌十二年秋雨连绵，汴京漕运总督在密室溺亡于一尺浅盆中，现场唯留一盏湿透却未灭的白纸悬灯。被贬看守旧档库的大理寺前录事「我」（顾长灯），受死者遗孤苏芷所托私查此案，却发现死者喉间封着三年前自己亲手封存的军械库火漆——当年让我背锅入狱的旧案，正借着一盏盏雨夜白灯逐个索命。",
    realms: [], // 无修仙等级体系，验证悬疑题材 [] 适配
    entities: [
      { id: "c_guchangdeng", kind: "character", name: "顾长灯", aliases: ["顾录事", "守库人"], tier: "main" },
      { id: "c_suzhi", kind: "character", name: "苏芷", aliases: ["苏二娘"], tier: "main" },
      { id: "c_peishu", kind: "character", name: "裴枢", aliases: ["裴少卿"], tier: "main" },
      { id: "c_zhongbo", kind: "character", name: "钟伯", aliases: ["老更夫"], tier: "minor" },
      { id: "l_jiudangku", kind: "location", name: "大理寺北院旧档库", aliases: ["旧档库"], tier: "main" },
      { id: "l_caoyunfu", kind: "location", name: "漕运总督府别院", aliases: ["总督别院"], tier: "main" },
      { id: "l_guihuadu", kind: "location", name: "鬼市槐花渡", aliases: ["槐花渡"], tier: "main" },
      { id: "i_baizhideng", kind: "item", name: "桐油白纸悬灯", aliases: ["白纸灯"], tier: "main" },
      { id: "i_huoqi", kind: "item", name: "神机营残缺火漆印", aliases: ["残印"], tier: "main" },
      { id: "f_dalisi", kind: "faction", name: "大理寺", tier: "main" },
      { id: "f_xuedeng", kind: "faction", name: "悬灯人", tier: "main" },
    ],
    initial: [
      { entity: "c_guchangdeng", slot: "位置", value: "l_jiudangku" },
      { entity: "c_guchangdeng", slot: "生死", value: "存活" },
      { entity: "c_guchangdeng", slot: "伤势", key: "left_hand", value: "三年前诏狱夹棍致左手无名指微僵，阴雨作痛" },
      { entity: "c_guchangdeng", slot: "目标", value: "借漕运溺亡案翻查三年前神机营火漆失窃真凶" },
    ],
    threads: [
      { id: "th_fire_wax", title: "死者喉间神机营火漆从何而来", plant_ch: 1, payoff_ch: 8 },
      { id: "th_paper_lamp", title: "淋雨不灭的桐油白纸悬灯制法与造灯匠身份", plant_ch: 2, payoff_ch: 10 },
      { id: "th_peishu_deal", title: "裴少卿默许顾长灯私查背后的朝堂交易", plant_ch: 3, payoff_ch: 12 },
    ],
    rules: [
      { kind: "social", key: "宵禁铁律", value: "汴京戌正击鼓宵禁，无大理寺铜鱼符夜行者杖六十" },
      { kind: "ability", key: "无超凡设定", value: "纯冷硬古典推理，一切奇诡死状均须有物理或毒理实证解释" },
    ],
  };

  const entities: Entity[] = bible.entities.map((e) => ({
    id: e.id,
    kind: e.kind,
    name: e.name,
    aliases: e.aliases || [],
    tier: e.tier || "main",
    first_ch: 1,
    status: "active",
  }));

  const worldRules: WorldRule[] = (bible.rules || []).map((r, idx) => ({
    kind: r.kind,
    key: r.key,
    value: r.value,
    rank: idx,
  }));

  const outline: OutlinePlan = {
    chapters: [
      {
        ch: 1,
        act: "已写原稿",
        title: "浅盆里的溺死鬼",
        summary: "秋雨夜苏芷叩开旧档库木门，带我潜入漕运别院验尸：苏总督跪死在一尺浅铜盆前，喉间卡着半枚神机营火漆。",
      },
      {
        ch: 2,
        act: "已写原稿",
        title: "雨泼不灭的白纸灯",
        summary: "我在廊下取走那盏淋雨不灭的白纸灯，剖开灯骨发现夹着半页浸透白矾的旧漕船货单；门外传来大理寺官靴声。",
      },
      {
        ch: 3,
        act: "已写原稿",
        title: "裴少卿的铜鱼符",
        summary: "昔日同僚裴枢带人封锁别院，认出躲在暗阁的我却未点破，临走故意将一枚夜间通行的铜鱼符遗在窗台，限我三日内去槐花渡查清白矾货源。",
      },
      {
        ch: 4,
        act: "第一卷·鬼市寻矾（续写规划）",
        title: "槐花渡的哑巴灯匠",
        summary: "持铜鱼符夜探鬼市槐花渡，顺着白矾批号找到专扎丧仪纸灯的哑巴老匠，却见灯铺梁上刚挂起第二盏写着户部侍郎生辰的新灯。",
      },
      {
        ch: 5,
        act: "第一卷·鬼市寻矾（续写规划）",
        title: "第二具跪尸",
        summary: "赶往户部侍郎宅邸示警仍迟一步，侍郎以同样姿势溺于书房洗笔槽；我在现场抓获潜伏的苏芷，逼问出她隐瞒的父亲遗信。",
      },
      {
        ch: 6,
        act: "第一卷·鬼市寻矾（续写规划）",
        title: "旧档库失火之夜",
        summary: "回旧档库核对永昌九年漕船底账时遭遇黑衣人纵火灭迹，老更夫钟伯为护暗格账册重伤，临昏迷前指认纵火者使的是大理寺制式横刀。",
      },
      {
        ch: 7,
        act: "第二卷·火漆旧账（续写规划）",
        title: "死牢里的前任库吏",
        summary: "借裴枢手令提审死牢中疯癫的前任火漆库吏，从其墙上抓痕破译出当年被掉包的三箱军械流向了汴河水师。",
      },
      {
        ch: 8,
        act: "第二卷·火漆旧账（续写规划）",
        title: "喉间火漆之谜揭晓",
        summary: "复盘两具溺尸肺部水藻与火漆碎屑，揭开凶手利用特制白矾迷烟致幻、再令死者自行吞印溺亡的手法（收：th_fire_wax）。",
      },
      {
        ch: 9,
        act: "第三卷·长街悬灯（续写规划）",
        title: "第三盏灯写着我的名字",
        summary: "悬灯人将第三盏白纸灯直接挂在大理寺正门石狮上，灯面朱砂赫然写着「顾长灯」与三年前神机营案卷宗号。",
      },
      {
        ch: 10,
        act: "第三卷·长街悬灯（续写规划）",
        title: "造灯人真身",
        summary: "设局引蛇出洞，查明不灭白纸灯实为神机营失传的水战信号灯，造灯者正是当年假死脱身的副统领（收：th_paper_lamp）。",
      },
      {
        ch: 11,
        act: "第三卷·长街悬灯（续写规划）",
        title: "裴枢摊牌",
        summary: "裴枢在汴河画舫与我对峙，坦白借我之手清除政敌、换取重开旧案圣旨的朝堂筹码（收：th_peishu_deal）。",
      },
      {
        ch: 12,
        act: "第三卷·长街悬灯（续写规划）",
        title: "雨歇天明",
        summary: "金殿之上呈上原稿铁证与三枚血火漆，真凶伏法；我归还大理寺官袍，撑伞走入汴京初晴长街。",
      },
    ],
  };

  const ch1Paras = [
    {
      seq: 0,
      pid: "p001-001",
      scene: "s1",
      text: "永昌十二年的秋雨下了整整九天，大理寺北院旧档库的霉味重得能拧出水来。我把炭盆往脚边勾了勾，左手无名指那截被夹棍折断过的旧骨头又在突突地跳。",
    },
    {
      seq: 1,
      pid: "p001-002",
      scene: "s1",
      text: "三更梆子刚落，库房外头那扇三年没人敲过的榆木门忽然响了三下——两轻一重，是当年大理寺勘验科出急现场的暗叩。",
    },
    {
      seq: 2,
      pid: "p001-003",
      scene: "s2",
      text: "苏总督就跪在书房正中的黄铜洗脸盆前。盆里的水不满一尺，刚够没过口鼻；一个身高八尺、早年在水师搏过浪的武将，双手平放在膝盖上，一动没动地把自己淹死在了这一汪浅水里。我捏开他冻硬的下颌，借着烛火往喉咙深处照了一眼——半枚暗红色的火漆正卡在会厌上，断口那道神机营云雷纹，我闭着眼都摸得出来。",
    },
  ];

  const ch2Paras = [
    {
      seq: 0,
      pid: "p002-001",
      scene: "s1",
      text: "回廊外的雨斜着往屋檐里灌，唯独挂在檐角铁钩上的那盏白纸灯亮得邪性。雨水顺着纸面往下淌，灯芯却连晃都没晃一下。",
    },
    {
      seq: 1,
      pid: "p002-002",
      scene: "s1",
      text: "“别碰灯绳，上头抹了生漆。”我拦住苏芷伸出去的手，用袖里挑卷宗的竹签把灯摘下来，顺着底座竹篾一挑，里头卷着半页浸过白矾水的旧货单，墨迹只剩一行：永昌九年冬，槐花渡夜驳三号。",
    },
  ];

  const ch3Paras = [
    {
      seq: 0,
      pid: "p003-001",
      scene: "s1",
      text: "院门被巡城武侯一脚踹开的时候，我正缩在博古架后的夹壁里屏住呼吸。十几把牛油火把将别院照得通明，为首那双皂靴停在离夹壁只有半步的青砖上。",
    },
    {
      seq: 1,
      pid: "p003-002",
      scene: "s1",
      text: "“死因记急症痰厥，今夜在场诸人不得外传。”是裴枢的声音，比三年前升任少卿时更冷了些。他背过身去，手指在靠窗的案几上轻轻一磕，“当——”的一声轻响，一枚大理寺夜间通行的铜鱼符留在了窗台积灰上。我知道，那是留给我的。",
    },
  ];

  const deltas: Delta[] = [
    { id: 1, ch: 0, version: null, entity: "c_guchangdeng", slot: "位置", key: "", op: "set", value: "l_jiudangku", days: null, quote: null, pid: null, source: "bible", void: 0 },
    { id: 2, ch: 0, version: null, entity: "c_guchangdeng", slot: "生死", key: "", op: "set", value: "存活", days: null, quote: null, pid: null, source: "bible", void: 0 },
    { id: 3, ch: 0, version: null, entity: "c_guchangdeng", slot: "伤势", key: "left_hand", op: "set", value: "左手无名指旧折微僵，阴雨作痛", days: null, quote: null, pid: null, source: "bible", void: 0 },
    { id: 4, ch: 1, version: 1, entity: "c_guchangdeng", slot: "位置", key: "", op: "set", value: "l_caoyunfu", days: 1, quote: "带我潜入漕运别院验尸", pid: "p001-003", source: "extract", void: 0 },
    { id: 5, ch: 1, version: 1, entity: "c_guchangdeng", slot: "持有物", key: "i_huoqi", op: "set", value: "从苏总督喉间取出的半枚神机营云雷纹火漆", days: null, quote: "半枚暗红色的火漆正卡在会厌上", pid: "p001-003", source: "extract", void: 0 },
    { id: 6, ch: 2, version: 2, entity: "c_guchangdeng", slot: "持有物", key: "i_baizhideng", op: "set", value: "檐角摘下的不灭白纸灯及夹层中的槐花渡白矾货单", days: null, quote: "里头卷着半页浸过白矾水的旧货单", pid: "p002-002", source: "extract", void: 0 },
    { id: 7, ch: 3, version: 3, entity: "c_guchangdeng", slot: "已知信息", key: "peishu_fish_tally", op: "set", value: "裴枢故意将大理寺夜行铜鱼符留在窗台，默许我三日内暗查槐花渡", days: 3, quote: "一枚大理寺夜间通行的铜鱼符留在了窗台积灰上", pid: "p003-002", source: "extract", void: 0 },
    { id: 8, ch: 3, version: 3, entity: "c_guchangdeng", slot: "目标", key: "", op: "set", value: "持裴枢留下的铜鱼符夜探鬼市槐花渡，追查永昌九年白矾货单与造灯匠", days: 3, quote: "我知道，那是留给我的。", pid: "p003-002", source: "extract", void: 0 },
  ];

  const facts = replayFactsFromDeltas(entities, deltas);
  const threads: Thread[] = bible.threads;
  const threadEvents: ThreadEvent[] = [
    { id: 1, thread: "th_fire_wax", ch: 1, version: 1, kind: "plant", quote: "半枚暗红色的火漆正卡在会厌上" },
    { id: 2, thread: "th_paper_lamp", ch: 2, version: 2, kind: "plant", quote: "雨水顺着纸面往下淌，灯芯却连晃都没晃一下" },
    { id: 3, thread: "th_peishu_deal", ch: 3, version: 3, kind: "plant", quote: "一枚大理寺夜间通行的铜鱼符留在了窗台积灰上" },
  ];

  const notes: NoteItem[] = [
    {
      id: 1,
      ch: 2,
      version: 2,
      entity: "i_baizhideng",
      text: "白纸灯灯绳抹有生漆，徒手触碰会起红疹留痕。",
      quote: "别碰灯绳，上头抹了生漆。",
    },
  ];

  const versionsMap: Record<string, VersionBundle> = {
    "1": {
      meta: { id: 1, ch: 1, parent: null, actor: "import", reason: "manuscript", created_at: 1796000100 },
      paragraphs: ch1Paras,
      scenes: [{ id: "s1", location: "l_jiudangku", characters: ["c_guchangdeng", "c_suzhi"] }],
      issues: [],
      extraction: null,
      context_pack: [],
    },
    "2": {
      meta: { id: 2, ch: 2, parent: null, actor: "import", reason: "manuscript", created_at: 1796000200 },
      paragraphs: ch2Paras,
      scenes: [{ id: "s1", location: "l_caoyunfu", characters: ["c_guchangdeng", "c_suzhi"] }],
      issues: [],
      extraction: null,
      context_pack: [],
    },
    "3": {
      meta: { id: 3, ch: 3, parent: null, actor: "import", reason: "manuscript", created_at: 1796000300 },
      paragraphs: ch3Paras,
      scenes: [{ id: "s1", location: "l_caoyunfu", characters: ["c_guchangdeng", "c_peishu"] }],
      issues: [],
      extraction: null,
      context_pack: [],
    },
  };

  const chapters: ChapterMeta[] = outline.chapters.map((oc) => ({
    ch: oc.ch,
    current: oc.ch <= 3 ? oc.ch : null,
    final: oc.ch <= 3,
    story_day: oc.ch <= 3 ? 1 : null,
    summary: oc.ch <= 3 ? oc.summary : null,
    title: oc.title || `第${oc.ch}章`,
    act: oc.act || "",
    outline_summary: oc.summary,
    plan:
      oc.ch === 4
        ? {
            story_day: 2,
            scenes: [
              { id: "s1", location: "l_guihuadu", characters: ["c_guchangdeng", "c_suzhi"] },
            ],
            beats: [
              {
                id: "b1",
                scene: "s1",
                text: "顾长灯亮出裴枢遗留的大理寺铜鱼符通过汴河暗哨，与苏芷乘小船潜入鬼市槐花渡。",
                threads: [{ thread: "th_peishu_deal", kind: "advance" }],
              },
              {
                id: "b2",
                scene: "s1",
                text: "按旧货单批号寻至河湾扎纸铺，试探哑巴灯匠对神机营白矾制灯法的反应。",
                threads: [{ thread: "th_paper_lamp", kind: "advance" }],
              },
              {
                id: "b3",
                scene: "s1",
                text: "在纸铺内堂暗梁发现刚糊好的第二盏不灭白纸灯，灯底赫然写着户部侍郎的生辰八字。",
                threads: [{ thread: "th_fire_wax", kind: "advance" }],
              },
            ],
          }
        : null,
    plan_approved: oc.ch <= 3,
    context_pack: [
      { name: "本章细纲", chars: 980, truncated: false },
      { name: "登场实体当前状态", chars: 1120, truncated: false },
      { name: "世界规则", chars: 340, truncated: false },
      { name: "线索提醒", chars: 420, truncated: false },
      { name: "写作风格与口吻锚点（第一人称蒸馏）", chars: 1460, truncated: false },
      { name: "近几章摘要", chars: 640, truncated: false },
      { name: "上一章结尾", chars: 490, truncated: false },
    ],
  }));

  return {
    id: "yeyu_onboard",
    bookTitle: bible.title,
    genreTag: "古风悬疑 · 残稿续写",
    nChapters: 12,
    bible,
    outline,
    entities,
    worldRules,
    threads,
    threadEvents,
    deltas,
    facts,
    notes,
    chapters,
    versionsMap,
    onboardInfo: {
      mode: "manuscript+outline" as const,
      writtenCh: 3,
      startCh: 4,
      nChapters: 12,
      prompt: "保持第一人称「我」的冷硬勘验官口吻，冲突处严格以已写前 3 章残稿为准，第 8 章前揭晓火漆死因。",
      approved: false,
      lastUpdatedTargets: [] as string[],
    },
    styleProfile: {
      pov: "第一人称「我」主视角（大理寺前录事顾长灯）",
      quoteStyle: "“……”",
      avgParaChars: 116,
      shortParaRatio: 0.29,
      dialogueRatio: 0.24,
      narrativeVoice:
        "冷硬派古典刑侦笔触：重尸格勘验、器物尺寸与潮湿阴冷感官细节，以克制的职业审视替代情绪渲染。",
      pacingHabit:
        "每章以一处反常物证切入，中段勘验推演，章末落在一个具体的致命信物或声响钩子上。",
      bannedWords: ["系统提示", "灵气复苏", "嘴角邪笑", "恐怖如斯"],
      characterVoices: [
        {
          entity: "c_guchangdeng",
          name: "顾长灯（我）",
          voice: "勘验行话精准，对官场世故看破不说破，自嘲里带着股死磕旧案的韧劲。",
        },
        {
          entity: "c_peishu",
          name: "裴枢",
          voice: "公事公办、句短威重，从不正面给承诺，只用动作和器物递话。",
        },
      ],
      exemplars: [
        {
          ch: 1,
          kind: "现场勘验描写",
          text: "盆里的水不满一尺，刚够没过口鼻；一个身高八尺、早年在水师搏过浪的武将，双手平放在膝盖上，一动没动地把自己淹死在了这一汪浅水里。",
        },
        {
          ch: 2,
          kind: "对话与物证细节",
          text: "“别碰灯绳，上头抹了生漆。”我拦住苏芷伸出去的手，用袖里挑卷宗的竹签把灯摘下来。",
        },
        {
          ch: 3,
          kind: "章末留白钩子",
          text: "手指在靠窗的案几上轻轻一磕，“当——”的一声轻响，一枚大理寺夜间通行的铜鱼符留在了窗台积灰上。我知道，那是留给我的。",
        },
      ],
    },
  };
}
