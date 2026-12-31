# QQPoker 美术记录

## 网页资源

预制资源位于 [web/public](web/public/)，前端构建时复制到 `web/dist/`。夜湖和动物头像使用 `image_gen` 预先生成，下方记录了原图和提示词。替换插画时请同步更新网页加载的 WebP 文件并重新构建。

| 用途 | 网页加载文件 | 原图 |
| --- | --- | --- |
| 夜湖背景 | [lake.webp](web/public/lake.webp) | [lake.png](web/public/lake.png) |
| 九个默认头像，CSS 按 3 × 3 裁切 | [avatars.webp](web/public/avatars.webp) | [avatars.png](web/public/avatars.png) |
| 站点标志和标签页图标 | [mark.svg](web/public/mark.svg) | SVG 源文件 |
| 牌桌颗粒纹理 | [grain.svg](web/public/grain.svg) | SVG 源文件 |
| 自用表情包，CSS 按 2 × 2 裁切 | [stickers.webp](web/public/stickers.webp) | 透明图集，文字由 [StickerIcon.vue](web/src/StickerIcon.vue) 叠加 |

QQ 头像由服务端通过 `/api/avatar/{handle}` 提供，加载失败时使用默认头像。牌桌主体、筹码、行动高亮和连胜火焰由 CSS 绘制。[Avatar.vue](web/src/Avatar.vue) 将四款 320 × 320 的透明 WebP 头像框叠在头像上，有钻石时在右下角显示蓝色 Gem 图标和可用钻石数量。扑克牌、投掷表情和打赏红包使用组件内的 SVG。红包金币由 [ReactionEffects.vue](web/src/ReactionEffects.vue) 使用 CSS 绘制，获胜金币和烟花由 [VictoryFx.vue](web/src/VictoryFx.vue) 使用 Canvas 绘制。

## 牌桌光效

盲注与人数旁的投票按钮使用静态青蓝、紫粉渐变。预约后换成时钟图标和「结算后投票」。[HexBallot.vue](web/src/HexBallot.vue) 用六边形晶体表示开启海克斯、金色黑桃表示切回普通。名单和票数用绿色对勾表示同意、红色叉号表示拒绝、灰蓝文字表示待投。平票时桌中央公示双方票数，再在投票板左上角标出新轮次。仅在同意票更多且开启海克斯时播放一次青紫、金粉色全屏扫光。切回普通或保留原模式使用桌面中央的短提示。

[HexCycle.vue](web/src/HexCycle.vue) 在顶栏下方居中显示三段进度条和宝石图标。青色实心段表示已结算的普通手，描边段表示当前手，灰色段表示剩余手数。三格满后改用彩色渐变，提示「下一手是海克斯」或「本手是海克斯」。窄屏在盲注与投票按钮下方预留独立一行。

循环中的前三手使用夜湖背景，第四手从机制介绍到结算使用 [style.css](web/src/style.css) 的 `.app.hex` 实时绘制海克斯背景。青蓝、紫红径向渐变上叠加重复锥形渐变的晶体切面，弧光在桌后缓慢移动；桌沿呈彩色金属光泽，桌布换为深蓝色。关闭动画后保留静态纹理和文字提示。

[HexIntro.vue](web/src/HexIntro.vue) 仅在海克斯手开局前全屏展示六边形徽章、彩色标题、规则和发牌倒计时。首轮徽章使用收缩、刷新、宝石、法杖、火焰和双剑图标，第二轮依次为金币、闪电、烧瓶、交叉箭头、雪花和层叠牌，第三轮依次为城堡、骰子、二进制、篝火和日蚀。牌面流光、溶解、切入和桌沿呼吸光见 [hex.css](web/src/hex.css)，发牌和分批翻面由 [deal.ts](web/src/deal.ts) 编排。

[HexBadge.vue](web/src/HexBadge.vue) 在公共牌下方常驻显示静态彩色渐变名称和圆形感叹号。整枚标签可点，展开深蓝底、彩色标题的分段说明卡，保留底部操作区。图鉴和开场用短句提示本手变化，说明卡按操作、效果和举例分段，命运投注的五档金额各起一行。窄屏将街次和观战等状态移到标签下方，给两侧下注金额留出空间。

右上角的「海克斯图鉴」使用青色书本图标和渐变文字，窄屏缩为「图鉴」或仅显示书本。[HexCatalog.vue](web/src/HexCatalog.vue) 以双列展示彩色名称与短句简介，窄屏改为单列滚动。本手生效的条目置顶并用青色描边标出。图鉴与开局介绍共用简介和 [HexEmblem.vue](web/src/HexEmblem.vue) 的六边形徽章。涉及具体牌面的例子放在详情卡中，「随机升级」按本手点数举例。

- 回归基本功先摆五张牌背，前三区域两张溶解并收拢空位，剩余三张带流光。结算揭晓后，[StackText.vue](web/src/StackText.vue) 让九枚星纹金币分两道弧线从桌中机制栏飞向本人余额，落点扫光并浮出「返还 +金额」。关闭动效时直接显示余额和返还金额。
- 终极刷新的换牌按钮位于本人手牌右侧，换牌时两张一起旋转并加彩边。质变：棱彩阶由 [PrismChoice.vue](web/src/PrismChoice.vue) 弹出双色描边的选牌窗，展示两张原牌、倒计时与超时提示。选定后只翻转并标记被刷新的那张，即使抽到相同牌面也能看出位置。
- 亮出你的剑先亮出一张公共牌，再亮出各人的一张底牌，正式翻牌不重复翻动已亮牌。
- 大法师返还由 [StackText.vue](web/src/StackText.vue) 在筹码数字上扫光、浮起彩色金额，再更新数字。孤勇者按剩余人数调节红色桌沿的亮度和呼吸周期，底池旁单独读取本手实际摊牌加成，2 人时显示 `+88%`。
- 来财和玻璃大炮在发牌后由 [LimitBurst.vue](web/src/LimitBurst.vue) 于参战座位的额度区爆出彩光。来财每人飞出 22 枚 CSS 金币并保留流光边框，玻璃大炮保留渐变数字。结算恢复默认额度样式。
- 科学狂人的五张公共牌从牌背到翻开均带彩边。「随机升级」在开局介绍、桌面标签和图鉴置顶项中显示本手点数，例如「随机升级：10」。仅本人手里命中该点数的牌加彩边，公共牌保持原样。[Card.vue](web/src/Card.vue) 每 0.8 秒切换一种渐变花色；关闭动画时静态显示四种小花色。摊牌按服务端选定的花色显示。
- 下雪天由 [Fireworks.vue](web/src/Fireworks.vue) 在桌边交替播放 SVG 烟花，每朵用两条路径绘制彩色和白色射线。他人头像下的「表情」按钮变为彩色，投掷时保留小图标和短促的命中光圈，去掉尾光、飞溅、碎片和投影。菜单显示本人剩余奖励次数；每人本手前 25 次成功投掷时，双方余额旁各浮起 `+10`。次数用完后菜单提示仍可投掷，保留轻量动效，不再飘字。
- 歌利亚巨人在两轮手牌和五张公牌背面到位后，依座位补发彩边第三张。三张牌呈扇形，手机上压缩间距，亮牌和结算仍按实际参与最佳五张的牌高亮。
- 屹立不倒在桌沿叠加黄色渐变呼吸光，未弃牌人数越多，光越亮、呼吸越快。底池旁显示当前摊牌可加的筹码。
- 命运之卡牌在首轮下注完成时扫过彩光。桌心显示已投和下一档目标，五张公牌背面按总额占 4,000 的比例同步填色。额外轮结束后，五张公牌保留彩色流光边框。底部 [Actions.vue](web/src/Actions.vue) 直接显示可投金额、补齐差额和目标牌型。
- 物理转魔法（黑桃、梅花）和魔法转物理（红桃、方片）分别用黑桃和红心图标，以蓝、红全屏光幕开场。前者的手牌与公牌带蓝色流光粗边，后者叠加红色发光边和跳动的火焰。关闭动画保留静态牌框。
- 物法皆修在揭晓后由 [DualityFx.vue](web/src/DualityFx.vue) 按已翻公牌依次闪红光或蓝光。数完后只发一次奖：红多时一个红包飞向桌心，黑多时一张黑牌飞向每位获池者，两红两黑时两种动效同时播放。两个 Canvas 分层绘制背景金币雨和落点爆散，复用金币纹理，多人获奖时分摊粒子。关闭动画或重新入桌直接显示到账数额。

[LakeFx.vue](web/src/LakeFx.vue) 在夜湖上叠加青金色浮光和流星。[style.css](web/src/style.css) 绘制静止的桌沿金边与行动头像的薄荷色光圈。胜利时桌后升起星芒金币，旋转光束由暖金、橙金、红金过渡到特殊档的青紫色。桌前和桌后金币复用同一套星纹图形。

普通投掷沿抛物线拖出短尾光。鲜花使用深浅粉色花瓣，番茄使用带高光的水滴和细小汁点，鸡蛋使用放大的蛋清、分层蛋黄和锯齿状碎壳。多人投掷重叠时保留主体和命中效果，减少散射粒子与尾光数量。以上效果均由本地 CSS、SVG 与 Canvas 绘制。

## [柴犬表情包](web/public/stickers.webp)

内置 `image_gen` 生成透明图集，按从左到右、从上到下的顺序对应「求打赏」「来梭哈」「放过我」「这能输」。以下为生成提示词。

Use case: stylized-concept. Asset type: ONE square 2 by 2 sprite atlas with genuine transparent background for a cute Chinese poker chat sticker set. Four perfectly equal square cells, no divider, each complete separate sticker centered inside its own quadrant, aligned centers 25%/75% across/down. Each fits 88% of its own cell with transparent padding all around, never touching another quadrant. Clean white die-cut sticker outline around every silhouette. Rich warm orange and cream anthropomorphic Shiba Inu mascot with short teal bandanna, same original design across the sheet. Oversized chibi head closeups, tiny paws, bold expressive faces, glossy dark eyes, thick chocolate outlines, high-end cartoon vector cel shading, readable at tiny scale. Top left: huge sparkly pleading wet eyes holding out a little round empty bowl with both paws begging for a tip. Top right: cheeky confident triumphant grin pushing forward colorful red and gold stacks of poker chips, sparks. Bottom left: eyes squeezed shut in panic, big tears, palms together praying for mercy, sweat drops. Bottom right: stunned, bulging white eyes tiny pupils, jaw dropped in appalled disbelief, blue shock lines. No words or letters or numbers anywhere, captions added separately by game. No background or shadows outside the individual stickers. No logos or watermark.

## [夜湖背景](web/public/lake.png)

Use case: stylized-concept. Asset type: edge-to-edge desktop browser game background plate, ultra wide landscape 2:1 composition. An exquisite atmospheric nighttime alpine lake, stylized hand-painted graphic game illustration, a midnight blue sky with scattered tiny luminous stars and a few elegant thin shooting-star streaks, moonlight blue and turquoise glow in layered distant mountains, textured dark pine tree silhouettes framing both edges, distant tiny warm lights of a cabin on far right shore and faint shimmering reflections. A small bright golden-ivory crescent moon in the upper LEFT at x=12%, y=20%. Beautiful premium fantasy painted art with crisp silhouettes, subtle film grain, restrained luminous cyan accents. Depth and atmosphere, rich deep saturated ink navy, not gloomy gray, not purple. Wide panoramic establishing view. Important: most of the center will be covered by a large game board; keep the center low contrast, place key details at the very far sides, sky in top third, no foreground objects except silhouetted pine branches in bottom corners. Leave uppermost edge dark navy for overlay. No people, no typography, no symbols, no poker table, no cards, no game UI, no interface, no text, no border. A finished full bleed illustration.

## [九个头像](web/public/avatars.png)

Use case: stylized-concept. Asset type: one SQUARE full bleed avatar atlas, EXACTLY 3 columns x 3 rows of nine equal square tiles, NO margins NO gutters or grid lines. Tile boundaries exactly at 1/3 and 2/3. In each tile draw a distinct, original and very charming animal player portrait in a premium contemporary illustrated adventure card game, beautiful clean bold shape language with dark fine outlines, polished cel shading, soft rim light, vivid color. Each a close-up, head and shoulders, 3/4 pose, eyes and nose CENTERED IN ITS TILE so that an inscribed circle works as a crop; faces fill their entire respective cells, contrast against simple colorful gradient backdrops. All adults with personality and a confident playful poker face, no text or symbols. Row 1: A smiling orange Shiba Inu dog wearing a dark blue neck scarf on sky blue, a rakish red fox rogue on pale apricot, a gray tuxedo cat in a teal hoodie on turquoise. Row 2: A tan bear in sunglasses against sunflower, a snowy owl with round glasses on plum purple, a cool gray wolf in blue on blue. Row 3: a proud white bunny with a little beret against pink, a handsome raccoon with mask markings on mint, a playful red panda on coral orange. No logos, no cards, no words, no typography, no watermark, no circles/frames. Completely separate square portraits of equal size. Square image.

## 头像框设计与生成提示词

共用要求为正视、对称、方形透明底，中央圆形镂空，轮廓完整，60 像素下可辨识的立体游戏插画，画面仅含框体。前三款使用内置 `image_gen` 生成。

- [冰蓝银边](web/public/frame-low.webp) 使用抛光银环、冰蓝珐琅与四向蓝色菱形宝石。
- [翡翠金翼](web/public/frame-medium.webp) 使用亮金圆环、贴合下缘的对称金翼和底部切面绿宝石。
- [紫金皇冠](web/public/frame-high.webp) 使用紫水晶金边圆环、顶部三尖金冠与底部紫金卷饰。
- [幻彩鎏金](web/public/frame-gilt.webp) 以矢量绘制的双层鎏金圆环包住彩色棱镜切面，上方镶四芒星，两侧和底部点缀宝石，金色羽饰沿下缘收拢。兑换面板中单独占一行，标记为「最高档」。

幻彩鎏金的备选插画提示词（内置 `image_gen`，透明背景）：

Use case: stylized-concept. Asset type: single square game UI avatar frame, isolated on genuine transparency, no other objects. A legendary rainbow gilt circlet, a polished rich liquid gold double rim entwined with sweeping iridescent enamel and large faceted prismatic crystal inlays shifting from rose and violet through vivid turquoise to warm amber. One small radiant four-point diamond star in a gold setting integrated into the top, balanced by a small gem below. Luxurious, stylized, dimensional, crisp, strong specular highlights and defined dark gold bevels, a bold silhouette that reads at 60px on navy. Perfectly front-on, circular, centered and symmetrical. Large perfectly round completely TRANSPARENT empty portrait opening centered at 50%,50%, diameter about 72% of canvas. Entire outer frame fits with a small transparent margin. Do not intrude into opening. No face, lettering, logo, backdrop, crown, long wings, loose particles, shadow or glow outside the frame.
