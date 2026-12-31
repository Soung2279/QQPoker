import type { HexSummary } from './game'

// Frozen pool of the pre-catalog server. New servers supply their own pool in welcome.
export const legacyHexCatalog:HexSummary[] = [
  {id:'basic', title:'回归基本功', description:'翻牌、转牌、河牌各开 1 张。结算后，每人返还本手实际投入的 50%。'},
  {id:'refresh', title:'终极刷新', description:'首次行动前有一次机会同时换掉两张手牌。10 秒内未选择则保留原牌。'},
  {id:'prism', title:'质变：棱彩阶', description:'首次下注前，点选 1 张手牌刷新。新牌从额外牌池随机抽取，为 J、Q、K 或 A。'},
  {id:'mage', title:'大法师', description:'除盲注外，每次投入筹码有 50% 概率返还本次投入的 15%～30%。返还不计分。'},
  {id:'lone', title:'孤勇者', description:'比牌人数越少，底池加成越高。2 人比牌翻倍，10 人无加成。弃牌独赢不加成。'},
  {id:'blade', title:'亮出你的剑', description:'提前翻开前三张公共牌中的一张，再随机亮出每人一张手牌，全桌可见。'},
  {id:'wealth', title:'来财', description:'每人额外获得 3,000 临时投注额度，本手最多可用 6,000。结算后失效。'},
  {id:'glass', title:'玻璃大炮', description:'赢得的底池额外增加 30%；没赢到池的人额外损失本手投入的 30%。'},
  {id:'science', title:'科学狂人', description:'五张公共牌要么全是 2～10，要么全是 J、Q、K、A。两种情况各占一半。'},
  {id:'ace', title:'升级：A', description:'你的手牌 A 可以变成任意花色。摊牌时自动选出最强组合。'},
  {id:'king', title:'升级：K', description:'你的手牌 K 可以变成任意花色。摊牌时自动选出最强组合。'},
  {id:'snow', title:'下雪天', description:'向其他玩家投掷表情只需冷却 0.5 秒，每次双方各得 10 筹码，不计分。'},
  {id:'giant', title:'歌利亚巨人', description:'每人多发一张手牌，三选二自动取最强组合。赢得的底池额外增加 15%。'}
]
