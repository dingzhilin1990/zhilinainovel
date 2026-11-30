"""界面主题 —— 一套「深空蓝 · 玻璃冷光」的视觉语言。

设计参照：QuietTV 品牌页（深蓝底、玻璃面板、白色大标题、发光的选中态）。
落到写作工具上有三个约束：

1. **正文要能久读**：底色用深蓝黑而不是纯黑，正文区用低饱和冷白，避免纯白刺眼；
2. **强调色只有一个**：亮蓝负责"主要动作"和"当前选中"，粉紫只用于极少数提醒，
   否则整页会像仪表盘一样吵；
3. **玻璃面板必须可读**：半透明面板下垫一层深色渐变，文字对比度不低于 7:1。

所有类名沿用 v0.4–v0.7 的 `zin-*`，页面代码不需要改，只换皮。
"""

from __future__ import annotations

import streamlit as st

CSS = """
<style>
:root{
  /* 底色：从深海蓝到近黑，避免大块纯黑 */
  --bg-0:#050D19;
  --bg-1:#08182B;
  --bg-2:#0B2138;
  --glass:rgba(18,44,72,.55);
  --glass-2:rgba(24,54,86,.42);
  --glass-3:rgba(12,32,54,.72);
  --hair:rgba(126,182,246,.16);
  --hair-2:rgba(126,182,246,.09);

  /* 文字 */
  --ink:#EAF3FF;
  --ink-2:#B7CCE2;
  --ink-3:#7E97B2;

  /* 语义色 */
  --seal:#4FA8F5;
  --seal-dark:#2E7CD6;
  --seal-soft:rgba(79,168,245,.16);
  --jade:#48C9A9;
  --jade-soft:rgba(72,201,169,.14);
  --amber:#F0B45A;
  --amber-soft:rgba(240,180,90,.14);
  --pink:#E8558F;
  --pink-soft:rgba(232,85,143,.16);

  --radius:16px;
  --radius-sm:11px;
  --shadow:0 18px 44px -26px rgba(0,0,0,.9), inset 0 1px 0 rgba(255,255,255,.06);
  --glow:0 0 0 1px rgba(79,168,245,.35), 0 10px 34px -16px rgba(79,168,245,.65);
  --serif:"Songti SC","Noto Serif SC","Source Han Serif SC","STSong",serif;
  --sans:-apple-system,BlinkMacSystemFont,"PingFang SC","HarmonyOS Sans SC",
         "Microsoft YaHei","Hiragino Sans GB",sans-serif;
}

/* ---------- 底色与排版 ---------- */
[data-testid="stAppViewContainer"], .stApp{
  background:
    radial-gradient(1100px 620px at 50% -18%, rgba(58,132,214,.34) 0%, rgba(58,132,214,0) 62%),
    radial-gradient(760px 520px at 92% 6%, rgba(32,96,168,.26) 0%, rgba(32,96,168,0) 66%),
    radial-gradient(680px 460px at 4% 42%, rgba(24,78,140,.20) 0%, rgba(24,78,140,0) 70%),
    linear-gradient(180deg, var(--bg-1) 0%, var(--bg-0) 55%, #040A13 100%);
  background-attachment:fixed;
  color:var(--ink);
}
[data-testid="stHeader"]{background:transparent; height:0;}
[data-testid="stToolbar"]{right:1rem;}
#MainMenu, footer{visibility:hidden;}
[data-testid="stToolbar"], [data-testid="stAppDeployButton"], [data-testid="stDecoration"],
[data-testid="stStatusWidget"]{display:none !important;}

[data-testid="stMainBlockContainer"], .block-container{
  padding-top:1.1rem; padding-bottom:4rem; max-width:1380px;
}
html, body, [class*="css"]{font-family:var(--sans); -webkit-font-smoothing:antialiased;}
h1,h2,h3,h4{color:var(--ink); letter-spacing:-.01em;}
h1{font-size:1.58rem !important; font-weight:700;}
h2{font-size:1.16rem !important; font-weight:650; margin-top:.4rem;}
h3{font-size:1rem !important; font-weight:600;}
p, li, label, span{color:var(--ink-2);}
hr{margin:1.1rem 0; border-color:var(--hair);}
a{color:#7CC3FF;}

/* ---------- 侧边栏 ---------- */
[data-testid="stSidebar"]{
  background:linear-gradient(180deg, rgba(9,26,44,.96) 0%, rgba(5,13,25,.98) 100%);
  border-right:1px solid var(--hair);
  box-shadow:inset -1px 0 0 rgba(255,255,255,.03);
}
[data-testid="stSidebar"] > div{padding-top:.6rem;}
[data-testid="stSidebar"] h1,
[data-testid="stSidebar"] h2,
[data-testid="stSidebar"] h3{color:var(--ink);}
[data-testid="stSidebar"] hr{margin:.7rem 0; border-color:var(--hair-2);}

/* 侧边栏里的按钮 = 导航项 */
[data-testid="stSidebar"] .stButton button{
  justify-content:flex-start;
  text-align:left;
  background:transparent;
  border:1px solid transparent;
  color:var(--ink-2);
  font-weight:500;
  padding:.44rem .65rem;
  border-radius:11px;
  box-shadow:none;
}
[data-testid="stSidebar"] .stButton button:hover{
  background:rgba(126,182,246,.09);
  color:var(--ink);
  border-color:var(--hair);
}
[data-testid="stSidebar"] .stButton button p{color:inherit; font-size:.93rem;}
/* 选中项：白色玻璃药丸，和 QuietTV 的选中态一致 */
[data-testid="stSidebar"] .stButton button[kind="primary"],
[data-testid="stSidebar"] [data-testid="stBaseButton-primary"]{
  background:linear-gradient(180deg, rgba(238,246,255,.97), rgba(214,231,250,.92)) !important;
  color:#0A2035 !important;
  border-color:rgba(255,255,255,.85) !important;
  box-shadow:0 8px 22px -12px rgba(120,190,255,.9), inset 0 1px 0 #fff;
}
[data-testid="stSidebar"] .stButton button[kind="primary"]:hover,
[data-testid="stSidebar"] [data-testid="stBaseButton-primary"]:hover{
  background:linear-gradient(180deg,#FFFFFF, #E4F0FF) !important;
}
[data-testid="stSidebar"] .stButton button[kind="primary"] p,
[data-testid="stSidebar"] [data-testid="stBaseButton-primary"] p{
  color:#0A2035 !important; font-weight:650;
}

/* ---------- 按钮 ---------- */
.stButton button, .stDownloadButton button{
  border-radius:var(--radius-sm);
  border:1px solid var(--hair);
  background:rgba(255,255,255,.045);
  color:var(--ink);
  font-weight:500;
  transition:border-color .16s ease, color .16s ease, background .16s ease, box-shadow .16s ease;
  box-shadow:none;
}
.stButton button:hover, .stDownloadButton button:hover{
  border-color:rgba(79,168,245,.65);
  color:#EAF6FF;
  background:rgba(79,168,245,.14);
  box-shadow:0 0 0 1px rgba(79,168,245,.18);
}
.stButton button:active, .stButton button:focus:not(:active){border-color:var(--seal); color:var(--seal);}
.stButton button[kind="primary"],
[data-testid="stBaseButton-primary"]{
  background:linear-gradient(180deg,#5CB4FB 0%, #2E7CD6 100%);
  border-color:rgba(140,205,255,.75);
  color:#04121F;
  font-weight:650;
  box-shadow:0 12px 28px -16px rgba(79,168,245,.95), inset 0 1px 0 rgba(255,255,255,.35);
}
.stButton button[kind="primary"]:hover{
  background:linear-gradient(180deg,#78C4FF 0%, #3A8AE4 100%);
  border-color:#BFE2FF;
  color:#04121F;
}
.stButton button[kind="primary"] p{color:#04121F !important; font-weight:650;}
.stButton button[kind="primary"]:focus:not(:active){color:#04121F;}
[data-testid="stBaseButton-primaryFormSubmit"],
button[kind="primaryFormSubmit"],
[data-testid="stFormSubmitButton"] button{
  background:linear-gradient(180deg,#5CB4FB 0%, #2E7CD6 100%) !important;
  border-color:rgba(140,205,255,.75) !important;
  color:#04121F !important;
}
[data-testid="stBaseButton-primaryFormSubmit"] p,
button[kind="primaryFormSubmit"] p,
[data-testid="stFormSubmitButton"] button p{color:#04121F !important; font-weight:650;}

/* ---------- 表单控件 ---------- */
[data-baseweb="input"], [data-baseweb="textarea"], [data-baseweb="select"] > div,
[data-testid="stNumberInput"] input, [data-testid="stTextInput"] input{
  border-radius:var(--radius-sm) !important;
  border-color:var(--hair) !important;
  background:rgba(6,20,36,.75) !important;
  color:var(--ink) !important;
}
[data-baseweb="input"] input, [data-baseweb="textarea"] textarea,
[data-baseweb="select"] input{color:var(--ink) !important;}
[data-baseweb="input"]:focus-within, [data-baseweb="textarea"]:focus-within{
  border-color:var(--seal) !important;
  box-shadow:0 0 0 3px rgba(79,168,245,.18) !important;
}
[data-baseweb="select"] ul, [data-baseweb="popover"]{background:#0B2138 !important;}
[data-baseweb="menu"] li{color:var(--ink-2) !important;}
[data-baseweb="menu"] li:hover{background:rgba(79,168,245,.18) !important;}
.stTextArea textarea{
  border-radius:var(--radius-sm);
  line-height:1.9;
  color:var(--ink);
  background:rgba(6,20,36,.75);
}
.zin-manuscript textarea{
  font-family:var(--serif);
  font-size:1.02rem;
  line-height:2.1;
  letter-spacing:.015em;
}
[data-testid="stFileUploader"] section{
  border-radius:var(--radius); border:1px dashed var(--hair);
  background:rgba(255,255,255,.035);
}
[data-testid="stFileUploader"] small{color:var(--ink-3);}
[data-testid="stForm"]{
  border:1px solid var(--hair); border-radius:var(--radius);
  background:var(--glass-2); padding:1rem 1.1rem;
  backdrop-filter:blur(12px);
}
[data-testid="stSlider"] [role="slider"]{background:var(--seal);}
[data-testid="stCheckbox"] label span{color:var(--ink-2);}
[data-testid="stToggle"] label{color:var(--ink-2);}

/* ---------- 指标卡 ---------- */
[data-testid="stMetric"]{
  background:var(--glass);
  border:1px solid var(--hair);
  border-radius:var(--radius);
  padding:.8rem .95rem;
  box-shadow:var(--shadow);
  backdrop-filter:blur(14px);
}
[data-testid="stMetricLabel"] p{color:var(--ink-3); font-size:.78rem; font-weight:500;}
[data-testid="stMetricValue"]{color:var(--ink); font-weight:680; font-size:1.5rem;}
[data-testid="stMetricDelta"]{font-size:.75rem;}

/* ---------- 容器 / 展开面板 ---------- */
[data-testid="stVerticalBlockBorderWrapper"]{
  border-radius:var(--radius);
  background:var(--glass-2);
  border:1px solid var(--hair);
  backdrop-filter:blur(10px);
}
[data-testid="stExpander"]{
  border:1px solid var(--hair); border-radius:var(--radius);
  background:var(--glass-2); overflow:hidden;
}
[data-testid="stExpander"] summary{padding:.55rem .85rem; font-weight:530; color:var(--ink-2);}
[data-testid="stExpander"] summary:hover{color:var(--seal);}
[data-testid="stExpander"] summary svg{fill:var(--ink-3);}

/* ---------- 标签页 ---------- */
[data-baseweb="tab-list"], [data-testid="stTabs"] [role="tablist"]{
  gap:4px; background:rgba(255,255,255,.04); padding:4px;
  border-radius:13px; border:1px solid var(--hair);
  width:fit-content !important; min-width:0;
  backdrop-filter:blur(10px);
}
[data-testid="stTabs"] [role="tab"]{border-radius:10px; padding:2px 15px;}
[data-testid="stTabs"] [role="tab"][aria-selected="true"]{background:rgba(235,245,255,.94);}
[data-testid="stTabs"] [role="tab"] p{font-weight:530; color:var(--ink-2);}
[data-testid="stTabs"] [role="tab"][aria-selected="true"] p{color:#0A2035; font-weight:650;}
[data-baseweb="tab"]{
  border-radius:10px; padding:5px 15px; background:transparent;
  color:var(--ink-2); font-weight:520;
}
[data-baseweb="tab"][aria-selected="true"]{
  background:rgba(235,245,255,.94); color:#0A2035;
  box-shadow:0 6px 18px -10px rgba(0,0,0,.8);
}
[data-baseweb="tab-highlight"]{display:none;}
[data-baseweb="tab-border"]{display:none;}

/* ---------- 表格 ---------- */
[data-testid="stDataFrame"], [data-testid="stDataEditor"]{
  border-radius:var(--radius); overflow:hidden; border:1px solid var(--hair);
  background:rgba(6,20,36,.6);
}
[data-testid="stDataFrame"] [role="columnheader"]{
  background:rgba(126,182,246,.10) !important; color:var(--ink-2) !important;
}
[data-testid="stDataFrame"] [role="gridcell"]{color:var(--ink-2) !important;}

/* ---------- 提示条 ---------- */
[data-testid="stAlert"]{
  border-radius:var(--radius-sm); border:1px solid var(--hair);
  background:var(--glass-2); color:var(--ink-2);
}
[data-testid="stAlert"] p{color:var(--ink-2);}

/* ================================================================
   自定义组件
   ================================================================ */

/* 页头：玻璃面板 + 顶部冷光 */
.zin-hero{
  position:relative; overflow:hidden;
  display:flex; align-items:center; justify-content:space-between; gap:1.5rem;
  padding:1.25rem 1.45rem; margin-bottom:1.15rem;
  background:linear-gradient(135deg, rgba(30,74,124,.62) 0%, rgba(11,33,56,.72) 62%, rgba(8,24,43,.82) 100%);
  border:1px solid var(--hair); border-radius:20px;
  box-shadow:var(--shadow);
  backdrop-filter:blur(16px);
}
.zin-hero::before{
  content:""; position:absolute; inset:-60% 30% auto -10%; height:220%;
  background:radial-gradient(closest-side, rgba(96,180,255,.20), transparent 70%);
  pointer-events:none;
}
.zin-eyebrow{
  display:flex; align-items:center; gap:.6rem;
  font-size:.7rem; letter-spacing:.22em; text-transform:uppercase;
  color:#8CC8FF; font-weight:700; margin-bottom:.35rem;
}
.zin-eyebrow::before, .zin-eyebrow::after{
  content:""; height:1px; width:26px; flex-shrink:0;
  background:linear-gradient(90deg, rgba(140,200,255,0), rgba(140,200,255,.75));
}
.zin-eyebrow::after{background:linear-gradient(90deg, rgba(140,200,255,.75), rgba(140,200,255,0));}
.zin-title{font-size:1.68rem; font-weight:700; color:#F2F8FF; margin:0; line-height:1.25;
  text-shadow:0 6px 24px rgba(79,168,245,.28);}
.zin-sub{color:#A7C0D8; font-size:.86rem; margin-top:.35rem; line-height:1.6;}
.zin-hero-side{display:flex; align-items:center; gap:1.4rem; flex-shrink:0; position:relative;}
.zin-hero-stat{text-align:right;}
.zin-hero-stat b{display:block; font-size:1.28rem; color:#F2F8FF; font-weight:680;
  font-variant-numeric:tabular-nums;}
.zin-hero-stat span{font-size:.73rem; color:var(--ink-3);}

/* 进度环 */
.zin-ring{
  --pct:0;
  width:94px; height:94px; border-radius:50%;
  background:conic-gradient(var(--seal) calc(var(--pct) * 1%), rgba(255,255,255,.10) 0);
  display:grid; place-items:center; flex-shrink:0;
  box-shadow:0 0 26px -6px rgba(79,168,245,.55);
}
.zin-ring-inner{
  width:76px; height:76px; border-radius:50%;
  background:linear-gradient(180deg,#0B2138,#071426);
  display:grid; place-items:center; text-align:center; line-height:1.15;
}
.zin-ring-inner b{font-size:1.12rem; color:#F2F8FF; font-weight:700;}
.zin-ring-inner span{font-size:.62rem; color:var(--ink-3); display:block; margin-top:.1rem;}

/* 小指标条 */
.zin-stats{display:flex; gap:.55rem; flex-wrap:wrap; margin-bottom:1.1rem;}
.zin-stat{
  flex:1 1 0; min-width:132px;
  background:var(--glass); border:1px solid var(--hair);
  border-radius:var(--radius); padding:.72rem .85rem;
  box-shadow:var(--shadow); backdrop-filter:blur(12px);
}
.zin-stat-label{font-size:.75rem; color:var(--ink-3); display:flex; align-items:center; gap:.3rem;}
.zin-stat-value{font-size:1.34rem; font-weight:680; color:var(--ink); margin-top:.15rem; line-height:1.3;}
.zin-stat-value small{font-size:.76rem; font-weight:500; color:var(--ink-3); margin-left:.2rem;}
.zin-stat-hint{font-size:.72rem; color:var(--ink-3); margin-top:.1rem;}
.zin-stats-tight{display:grid; grid-template-columns:1fr 1fr; gap:.5rem;}
.zin-stats-tight .zin-stat{min-width:0; padding:.58rem .68rem;}
.zin-stats-tight .zin-stat-value{font-size:1.05rem;}

/* 区块标题 */
.zin-section{display:flex; align-items:baseline; gap:.55rem; margin:.3rem 0 .7rem;}
.zin-section h3{margin:0; font-size:1rem; font-weight:640; color:var(--ink);}
.zin-section span{font-size:.78rem; color:var(--ink-3);}

/* 卡片 */
.zin-card{
  background:var(--glass-2); border:1px solid var(--hair);
  border-radius:var(--radius); padding:.95rem 1.05rem;
  box-shadow:inset 0 1px 0 rgba(255,255,255,.05);
  backdrop-filter:blur(10px);
}
.zin-card + .zin-card{margin-top:.7rem;}
.zin-card-title{font-size:.8rem; color:var(--ink-3); font-weight:600; letter-spacing:.05em; margin-bottom:.45rem;}
.zin-card-body{font-size:.9rem; color:var(--ink-2); line-height:1.78;}

/* 每章字数柱状图 */
.zin-bars{display:flex; align-items:flex-end; gap:4px;}
.zin-bar{flex:1 1 0; min-width:4px; max-width:52px; height:100%; display:flex; flex-direction:column;
  justify-content:flex-end;}
.zin-bar i{display:block; width:100%; min-height:2px; border-radius:3px 3px 0 0;
  background:linear-gradient(180deg,#8FD3FF,#3A8AE4);
  box-shadow:0 0 12px -3px rgba(79,168,245,.7);}
.zin-bar:hover i{opacity:.82;}
.zin-bar.zero i{background:rgba(255,255,255,.10); box-shadow:none;}
.zin-axis{display:flex; gap:4px; padding-top:5px; margin-top:4px;
  border-top:1px solid var(--hair-2); margin-bottom:16px;}
.zin-axis span{flex:1 1 0; max-width:52px; text-align:center; font-size:.62rem; color:var(--ink-3);
  font-variant-numeric:tabular-nums;}
.zin-axis.many span{display:none;}

/* 状态点 */
.zin-dot{display:inline-block; width:7px; height:7px; border-radius:50%; margin-right:.42rem;
  vertical-align:middle; box-shadow:0 0 8px -1px currentColor;}
.zin-dot-planned{background:#5C7590; color:#5C7590;}
.zin-dot-draft{background:var(--amber); color:var(--amber);}
.zin-dot-final{background:var(--jade); color:var(--jade);}

/* 徽标 */
.zin-chip{
  display:inline-block; padding:.1rem .55rem; border-radius:999px;
  font-size:.7rem; font-weight:600; line-height:1.65; white-space:nowrap;
  border:1px solid transparent;
}
.zin-chip-seal{background:var(--seal-soft); color:#9BD3FF; border-color:rgba(79,168,245,.35);}
.zin-chip-jade{background:var(--jade-soft); color:#7FE3C8; border-color:rgba(72,201,169,.32);}
.zin-chip-amber{background:var(--amber-soft); color:#F7CE8C; border-color:rgba(240,180,90,.32);}
.zin-chip-mute{background:rgba(255,255,255,.06); color:var(--ink-3); border-color:var(--hair-2);}
.zin-chip-pink{background:var(--pink-soft); color:#FF9CC3; border-color:rgba(232,85,143,.34);}

/* 待办 */
.zin-todo{
  display:flex; gap:.65rem; padding:.62rem .75rem; border-radius:12px;
  border:1px solid var(--hair); background:rgba(255,255,255,.035); margin-bottom:.5rem;
}
.zin-todo:last-child{margin-bottom:0;}
.zin-todo-bar{width:3px; border-radius:3px; background:var(--hair); flex-shrink:0;}
.zin-todo-warn .zin-todo-bar{background:var(--pink); box-shadow:0 0 12px -2px var(--pink);}
.zin-todo-info .zin-todo-bar{background:var(--amber);}
.zin-todo-ok .zin-todo-bar{background:var(--jade);}
.zin-todo-body{min-width:0;}
.zin-todo-body b{display:block; font-size:.85rem; color:var(--ink); font-weight:600; margin-bottom:.1rem;}
.zin-todo-body span{font-size:.76rem; color:var(--ink-3); line-height:1.55;}

/* 空状态 */
.zin-empty{
  text-align:center; padding:2.6rem 1.5rem; border:1px dashed var(--hair);
  border-radius:18px; background:rgba(255,255,255,.03);
}
.zin-empty-icon{font-size:1.9rem; margin-bottom:.5rem; opacity:.8;}
.zin-empty b{display:block; color:var(--ink); font-size:1rem; margin-bottom:.3rem;}
.zin-empty p{color:var(--ink-3); font-size:.86rem; margin:0;}

/* 章节条目 */
.zin-chapter{
  display:flex; align-items:center; gap:.55rem;
  padding:.42rem .55rem; border-radius:9px; font-size:.84rem;
  color:var(--ink-2); border:1px solid transparent;
}
.zin-chapter-active{background:rgba(79,168,245,.16); border-color:rgba(79,168,245,.4);
  color:#D9EEFF; font-weight:600;}
.zin-chapter-num{color:var(--ink-3); font-variant-numeric:tabular-nums; font-size:.76rem; min-width:1.5rem;}
.zin-chapter-title{flex:1; overflow:hidden; text-overflow:ellipsis; white-space:nowrap;}
.zin-chapter-words{font-size:.72rem; color:var(--ink-3); font-variant-numeric:tabular-nums;}

/* 正文纸面：夜里的一张宣纸 */
.zin-paper{
  background:linear-gradient(180deg, rgba(10,26,44,.92), rgba(7,18,32,.96));
  border:1px solid var(--hair);
  border-radius:var(--radius); padding:1.7rem 1.9rem;
  font-family:var(--serif); font-size:1.04rem; line-height:2.1;
  color:#DCE9F7; white-space:pre-wrap;
  box-shadow:inset 0 1px 0 rgba(255,255,255,.05);
  max-height:62vh; overflow-y:auto;
}

/* 侧栏品牌 */
.zin-brand{display:flex; align-items:center; gap:.55rem; margin-bottom:.2rem;}
.zin-brand-mark{
  width:32px; height:32px; border-radius:10px;
  background:linear-gradient(180deg,#6CC0FF,#2E7CD6);
  color:#04121F; display:grid; place-items:center; font-size:.95rem; font-weight:700;
  box-shadow:0 10px 24px -12px rgba(79,168,245,.95), inset 0 1px 0 rgba(255,255,255,.5);
}
.zin-brand-text b{display:block; font-size:.95rem; color:var(--ink); line-height:1.2;}
.zin-brand-text span{font-size:.66rem; color:var(--ink-3); letter-spacing:.14em;}

/* 侧栏分组标题 */
.zin-navlabel{
  font-size:.66rem; letter-spacing:.18em; text-transform:uppercase;
  color:var(--ink-3); font-weight:700; margin:.85rem 0 .35rem .15rem;
}

/* 底部署名 */
.zin-foot{font-size:.68rem; color:var(--ink-3); text-align:center; margin-top:.6rem; line-height:1.7;}

/* 隐藏 Streamlit 自带的多余空隙 */
[data-testid="stVerticalBlock"] > [style*="height: 0px"]{display:none;}

/* 章节目录：紧凑左对齐 */
.st-key-chapter_list [data-testid="stVerticalBlock"]{gap:.12rem;}
.st-key-chapter_list .stButton button{
  justify-content:flex-start; text-align:left; padding:.3rem .5rem;
  border:1px solid transparent; background:transparent; font-size:.855rem;
  color:var(--ink-2); min-height:0; line-height:1.5;
}
.st-key-chapter_list .stButton button p{font-size:.855rem;}
.st-key-chapter_list .stButton button:hover{background:rgba(126,182,246,.1); color:var(--ink);
  border-color:transparent;}
.st-key-chapter_list .stButton button[kind="primary"]{
  background:rgba(79,168,245,.18); color:#D9EEFF;
  border-color:rgba(79,168,245,.42); box-shadow:none; font-weight:600;
}
.st-key-chapter_list .stButton button[kind="primary"] p{color:#D9EEFF; font-weight:600;}

/* 正文编辑区：夜读排版 */
.st-key-manuscript textarea{
  font-family:var(--serif);
  font-size:1.04rem;
  line-height:2.1;
  letter-spacing:.015em;
  background:linear-gradient(180deg, rgba(10,26,44,.95), rgba(7,18,32,.98));
  color:#DCE9F7;
  border-radius:var(--radius);
  border:1px solid var(--hair);
  caret-color:var(--seal);
}
.st-key-manuscript textarea:focus{border-color:rgba(79,168,245,.6);
  box-shadow:0 0 0 3px rgba(79,168,245,.14);}

/* 窄屏适配 */
@media (max-width: 900px){
  .zin-hero{flex-direction:column; align-items:flex-start;}
  .zin-hero-side{width:100%; justify-content:space-between;}
}
</style>
"""


def inject() -> None:
    """注入全局样式。每次 rerun 都会执行，Streamlit 会去重。"""
    st.markdown(CSS, unsafe_allow_html=True)
