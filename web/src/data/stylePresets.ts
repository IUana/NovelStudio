import type { Entity, StyleAssetItem, StyleSourceKind } from "@/types/studio";
import type { StyleProfile } from "@/store/useStudioStore";

export const DEFAULT_STYLE_ASSETS: StyleAssetItem[] = [
  {
    id: "preset_jiangnan_longzu",
    name: "江南 · 《龙族》燃丧电影风",
    source_kind: "preset",
    source_ref: "江南（代表期：《龙族》）",
    tags: ["第三人称", "电影镜头感", "少年孤独感", "热血反差", "日常贫嘴"],
    chunk_count: 0,
    rag_enabled: false,
    card: {
      metrics: {
        pov: "third",
        quote_style: "“”",
        avg_para_chars: 78,
        short_para_ratio: 0.34,
        dialogue_ratio: 0.38,
        avg_sent_chars: 21,
      },
      narrative_voice:
        "极具画面感的电影蒙太奇笔触，擅长用现代器物细节、天气光影烘托盛大而孤独的少年心事；在自嘲吐槽与悲壮决绝之间瞬间切换，情绪饱满却落点具体。",
      pacing_habit:
        "日常松弛吐槽段与高燃快切动作段强烈对比；大战前常压一段极安静的环境或回忆特写，随后短句连发拉满张力。",
      structural_craft:
        "开场偏爱具体生活切片或反差小细节切入，不平铺直叙交代背景；中段用轻松对话掩护暗流危机；章末善用镜头拉远留白或突如其来的宿命感转折收束。",
      dialogue_archetypes:
        "主角团常带嘴硬自嘲与冷不丁的烂话，越到生死关头越说轻巧话；上位者或宿敌台词优雅克制、字字带压迫感。",
      banned_words: ["恐怖如斯", "倒吸一口凉气", "邪魅一笑", "小怪兽", "绘梨衣", "卡塞尔"],
      exemplars: [
        {
          kind: "atmosphere",
          ch: 0,
          text: "暴雨把整条长街浇得像一块发亮的生铁，霓虹灯牌在水洼里碎成红蓝两色的光斑。少年蹲在便利店屋檐下，看着最后一点烟火被潮气摁灭，忽然觉得自己像极了散场后被忘在座位底下的旧票根。",
        },
        {
          kind: "dialogue",
          ch: 0,
          text: "“喂，真不考虑现在跑路吗？对面看起来像是能把咱们连人带车一起拆成废铁的规格。”甲把吃剩的半截糖棍咬碎。\n“跑不掉的。”乙低头拧紧刀柄上的缠绳，声音轻得像在讨论晚饭，“那就只能看看，到底是谁先碎了。”",
        },
      ],
    },
  },
  {
    id: "preset_jiangnan_jiuzhou",
    name: "江南 · 《九州缥缈录》苍凉史诗风",
    source_kind: "preset",
    source_ref: "江南（代表期：《九州缥缈录》）",
    tags: ["第三人称", "古典苍凉", "英雄史诗", "沙场气韵"],
    chunk_count: 0,
    rag_enabled: false,
    card: {
      metrics: {
        pov: "third",
        quote_style: "“”",
        avg_para_chars: 92,
        short_para_ratio: 0.26,
        dialogue_ratio: 0.3,
        avg_sent_chars: 24,
      },
      narrative_voice:
        "古典隽永而带旷野朔风之气，笔调苍凉悲悯；写王侯将相亦如写风雪旅人，重旌旗、铁甲、残阳、烈酒等粗粝质感，抒情内敛如古歌。",
      pacing_habit:
        "长镜头俯瞰山河大势与近景人物眉眼交替推进，关键决断处往往只用一两句极简短段定音。",
      structural_craft:
        "多用天地风物或旧日誓言起兴，把个人抉择嵌进大势倾轧之中；高潮战局不写繁琐招式升级，而重士气、孤勇与无可挽回的代价。",
      dialogue_archetypes:
        "台词半白半古而无酸腐文言，句式短促有金石声；少年意气与老将暮气分明，点到即止。",
      banned_words: ["铁甲依然在", "阿苏勒", "姬野", "恐怖如斯", "系统提示"],
      exemplars: [
        {
          kind: "atmosphere",
          ch: 0,
          text: "北风卷着碎雪掠过干涸的河床，残破的玄色旌旗在暮色里猎猎作响。远处的关城像一头伏在荒原尽头的巨兽，城头上没有灯火，只有寒鸦起落。",
        },
        {
          kind: "dialogue",
          ch: 0,
          text: "“这一去，身后就没有援军了。”老将按着垛口上的刀痕，没有回头。\n青年把酒囊系回鞍侧，翻身上马：“身后有城，城里有人，便够了。”",
        },
      ],
    },
  },
  {
    id: "preset_dangnianmingyue",
    name: "当年明月 · 冷幽默通俗史话风",
    source_kind: "preset",
    source_ref: "当年明月（《明朝那些事儿》）",
    tags: ["第三人称", "冷幽默", "短段反转", "人性拆解", "白话通透"],
    chunk_count: 0,
    rag_enabled: false,
    card: {
      metrics: {
        pov: "third",
        quote_style: "“”",
        avg_para_chars: 52,
        short_para_ratio: 0.52,
        dialogue_ratio: 0.26,
        avg_sent_chars: 17.5,
      },
      narrative_voice:
        "大白话讲透复杂博弈，平实直白里藏着犀利冷幽默；善用常识逻辑一眼戳破权谋伪装，调侃之余在写到气节与底线时骤然庄重滚烫。",
      pacing_habit:
        "大量一两句话独立成段制造顿挫与反转包袱（先铺垫正经架势，下一行单句拆台）；复杂局势拆成一二三点讲清利害。",
      structural_craft:
        "叙事讲究先抑后扬与信息差悬念：先写看似不起眼的举动卖个关子，再层层剥开背后的精密算计；章末常留一句耐人寻味的断语作钩子。",
      dialogue_archetypes:
        "人物对话精炼直给、潜台词极重，表面客套寒暄背后全是利益底牌的交锋。",
      banned_words: ["朱元璋", "王阳明", "家人们谁懂", "嘴角勾起一抹邪笑"],
      exemplars: [
        {
          kind: "inner_monologue",
          ch: 0,
          text: "在场所有人都以为他疯了。毕竟拿三百残兵去堵三千精骑的退路，怎么算都是一道送命题。\n但很遗憾，他不仅没疯，甚至比大堂里任何一个人都清醒。\n因为他算准了一件事——领兵的那位大人，比他更怕死。",
        },
      ],
    },
  },
  {
    id: "preset_luxun",
    name: "鲁迅 · 冷峻白描与反讽洞察风",
    source_kind: "preset",
    source_ref: "鲁迅（小说集《呐喊》《彷徨》）",
    tags: ["冷峻白描", "精炼短峭", "世相反讽", "细节如刀"],
    chunk_count: 0,
    rag_enabled: false,
    card: {
      metrics: {
        pov: "third",
        quote_style: "“”",
        avg_para_chars: 68,
        short_para_ratio: 0.36,
        dialogue_ratio: 0.32,
        avg_sent_chars: 19,
      },
      narrative_voice:
        "用词极俭省老辣，白描一两笔便勾出人物骨相与窘态；叙述语调冷静克制，带不动声色的反讽与深沉悲凉，善用极准确的动词与转折虚词（“然而”“大约”“便”）。",
      pacing_habit:
        "场面铺陈极省墨，从围观者的神色、手势与琐碎器物切入，在平淡冷寂的叙述中陡然刺出残酷真相。",
      structural_craft:
        "少写宏大奇观，多借茶馆、堂屋、街头等狭小公共空间的众生反应折射核心冲突；结局忌大团圆说教，重冷寂余味与荒诞对照。",
      dialogue_archetypes:
        "市井旁观者说话琐碎势利；核心人物台词短促滞重，常有欲言又止的沉默。",
      banned_words: ["一棵是枣树", "孔乙己", "闰土", "阿Q", "不由得心中一凛", "恐怖如斯"],
      exemplars: [
        {
          kind: "atmosphere",
          ch: 0,
          text: "油灯的火苗缩成豆大的一点，照出墙角几张灰暗的脸。外面的风大约是停了，然而屋里却愈发冷得紧，连堂上那口老钟的走动声，也显得格外迟钝。",
        },
      ],
    },
  },
  {
    id: "preset_higashino",
    name: "东野圭吾 · 冷克制社会派悬疑风",
    source_kind: "preset",
    source_ref: "东野圭吾（《白夜行》《嫌疑人X的献身》）",
    tags: ["第三人称", "零煽情白描", "多视角暗线", "日常悬疑", "章末钩子"],
    chunk_count: 0,
    rag_enabled: false,
    card: {
      metrics: {
        pov: "third",
        quote_style: "“”",
        avg_para_chars: 64,
        short_para_ratio: 0.38,
        dialogue_ratio: 0.44,
        avg_sent_chars: 18.5,
      },
      narrative_voice:
        "高度克制的平实白描，几乎不用华丽修辞与主观抒情，像冷静的摄影机只记录精确的时间、动作、视线停顿与生活证物细节，于日常平静下暗藏寒意。",
      pacing_habit:
        "对话占比高且逻辑严密，通过询问、试探与细微表情破绽推进叙事，行文干净利落、毫无赘肉。",
      structural_craft:
        "擅长多人物局部视角交替拼图，把关键动机藏在看似不起眼的生活细节（收据、时刻表、习惯动作）里；每章结尾必落在一个反常细节或认知错位上形成冷悬念。",
      dialogue_archetypes:
        "追查者提问礼貌克制却步步紧逼；隐藏秘密者回答滴水不漏，仅在某个生活小词上出现半秒停顿。",
      banned_words: ["桐原亮司", "唐泽雪穗", "汤川学", "倒吸一口凉气", "刹那间天地变色"],
      exemplars: [
        {
          kind: "dialogue",
          ch: 0,
          text: "“周四晚上八点左右，你确实一直在店里盘点吗？”甲合上记事本，随口问道。\n乙把擦干的玻璃杯放回架子上，动作没有一丝停顿：“是的，八点十分送货员还来签过单，你可以查收据。”\n甲点了点头，目光却落在柜台角落那把伞尖还在滴水的长柄黑伞上。周四并没有下雨。",
        },
      ],
    },
  },
  {
    id: "preset_gulong",
    name: "古龙 · 极简短句留白意境风",
    source_kind: "preset",
    source_ref: "古龙（中后期武侠冷峻散文诗体）",
    tags: ["第三人称", "极简短段", "留白意境", "快刀对决", "机锋台词"],
    chunk_count: 0,
    rag_enabled: false,
    card: {
      metrics: {
        pov: "third",
        quote_style: "“”",
        avg_para_chars: 34,
        short_para_ratio: 0.72,
        dialogue_ratio: 0.45,
        avg_sent_chars: 13.5,
      },
      narrative_voice:
        "极简散文诗式短句，重气氛蓄势与人性孤独，不写繁复招式拆解，只写出手前的冷汗、风声与出手后的死寂。",
      pacing_habit:
        "一句一段甚至半句一段，用高频换行制造呼吸停顿与拔刀前的窒息感；对决在三行之内分出胜负。",
      structural_craft:
        "像悬疑推理一样写江湖冲突：先渲染神秘来客与压迫感，层层逼出秘密，高潮一击即收，绝不拖泥带水。",
      dialogue_archetypes:
        "人物说话惜字如金、充满机锋与反问，常重复对方的关键词再翻出新意。",
      banned_words: ["李寻欢", "楚留香", "陆小凤", "恐怖如斯", "滔天灵力"],
      exemplars: [
        {
          kind: "atmosphere",
          ch: 0,
          text: "残秋。\n风很冷，酒却更冷。\n桌上的残烛已经烧到了尽头，握刀的手却依然稳如磐石。",
        },
      ],
    },
  },
];

export function assetToStyleProfile(
  asset: StyleAssetItem,
  entities: Entity[],
  baseStyle?: StyleProfile,
  blend = false
): StyleProfile {
  const m = asset.card.metrics;
  const povLabel =
    m.pov === "first"
      ? "第一人称「我」主视角叙事"
      : "第三人称视角叙事（严禁引号外出现「我」）";
  const quoteLabel = m.quote_style === "「」" ? "「……」" : "“……”";

  if (blend && baseStyle) {
    return {
      assetId: asset.id,
      assetName: `融合：原稿底色 × ${asset.name}`,
      sourceKind: "hybrid" as StyleSourceKind,
      ragEnabled: asset.rag_enabled,
      pov: baseStyle.pov,
      quoteStyle: baseStyle.quoteStyle,
      avgParaChars: m.avg_para_chars,
      shortParaRatio: m.short_para_ratio,
      dialogueRatio: m.dialogue_ratio,
      narrativeVoice: asset.card.narrative_voice,
      pacingHabit: asset.card.pacing_habit,
      structuralCraft: asset.card.structural_craft || "",
      dialogueArchetypes: asset.card.dialogue_archetypes || "",
      bannedWords: Array.from(new Set([...asset.card.banned_words, ...baseStyle.bannedWords])).slice(0, 14),
      characterVoices: baseStyle.characterVoices,
      exemplars: asset.card.exemplars.map((e) => ({
        ch: e.ch || 0,
        kind: e.kind,
        text: e.text,
      })),
    };
  }

  const chars = entities.filter((e) => e.kind === "character").slice(0, 4);
  const derivedVoices =
    chars.length > 0
      ? chars.map((c, idx) => ({
          entity: c.id,
          name: c.name,
          voice:
            idx === 0
              ? `贴合「${asset.name}」主角调性：${(asset.card.dialogue_archetypes || asset.card.narrative_voice).slice(0, 68)}`
              : `贴合「${asset.name}」对手/搭档调性，台词克制贴合人设，禁用现代违和套话。`,
        }))
      : [];

  return {
    assetId: asset.id,
    assetName: asset.name,
    sourceKind: asset.source_kind,
    ragEnabled: asset.rag_enabled,
    pov: povLabel,
    quoteStyle: quoteLabel,
    avgParaChars: m.avg_para_chars,
    shortParaRatio: m.short_para_ratio,
    dialogueRatio: m.dialogue_ratio,
    narrativeVoice: asset.card.narrative_voice,
    pacingHabit: asset.card.pacing_habit,
    structuralCraft: asset.card.structural_craft || "",
    dialogueArchetypes: asset.card.dialogue_archetypes || "",
    bannedWords: asset.card.banned_words,
    characterVoices: derivedVoices,
    exemplars: asset.card.exemplars.map((e) => ({
      ch: e.ch || 0,
      kind: e.kind,
      text: e.text,
    })),
  };
}
