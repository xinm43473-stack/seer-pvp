**端切换：** [电脑端说明](README-desktop.md) ｜ 手机端（当前）

## 一、首页
长按拖拽精灵头像

PVP库拖拽至切换标签为从PVP库删除，反之为添加

| | |
| :-: | :-: |
| <a href="docs/images/annotated/g2-center-add.png"><img src="docs/images/annotated/g2-center-add.png" alt="全量库拖精灵卡到圆钮加入PVP库"></a> | <a href="docs/images/annotated/g2-center-del.png"><img src="docs/images/annotated/g2-center-del.png" alt="PVP库拖精灵卡到圆钮移出PVP库"></a> |

拖拽至阵容UI自动切换至阵容继续拖拽至某一确定阵容松开为加入该阵容

| | |
| :-: | :-: |
| <a href="docs/images/annotated/g3-lineup-tab.png"><img src="docs/images/annotated/g3-lineup-tab.png" alt="拖到左下阵容图标自动切页"></a> | <a href="docs/images/annotated/g3-lineup-drop.png"><img src="docs/images/annotated/g3-lineup-drop.png" alt="落到阵容卡上松手自动加入"></a> |

长按移动放大镜（搜索）即可移动搜索UI位置

<p align="center"><a href="docs/images/annotated/g1-fab-drag.png"><img src="docs/images/annotated/g1-fab-drag.png" alt="长按搜索球拖动换位置" width="380" style="max-width:100%;height:auto;"></a></p>

## 二、阵容
阵容列表长按拖拽阵容卡上下滑动调整顺序

<p align="center"><a href="docs/images/annotated/g4-lineup-order.png"><img src="docs/images/annotated/g4-lineup-order.png" alt="长按阵容卡上下拖动调整顺序" width="380" style="max-width:100%;height:auto;"></a></p>

阵容详情页左右滑动切换上一套 / 下一套阵容

<p align="center"><a href="docs/images/annotated/g5-lineup-swipe.png"><img src="docs/images/annotated/g5-lineup-swipe.png" alt="阵容详情整页左右滑动切换阵容" width="380" style="max-width:100%;height:auto;"></a></p>

长按拖拽精灵卡到其他格子松开为交换位置，拖到空位松开为移动到该位置

<p align="center"><a href="docs/images/annotated/g6-lineup-slot.png"><img src="docs/images/annotated/g6-lineup-slot.png" alt="长按精灵卡拖到别的格子互换位置" width="380" style="max-width:100%;height:auto;"></a></p>

长按拖拽精灵卡到底部垃圾桶变红后松开为移出该阵容

<p align="center"><a href="docs/images/annotated/g7-lineup-trash.png"><img src="docs/images/annotated/g7-lineup-trash.png" alt="拖到底部垃圾桶变红再松手移出阵容" width="380" style="max-width:100%;height:auto;"></a></p>

拖拽精灵卡时另一根手指可滑动页面，停在屏幕边缘时自动滚动
点击已有精灵菜单中的「更换位置」是重新挑选一只精灵替换，不是移动位置

## 三、体系
布局图单指拖拽移动画布，双指捏合缩放画布
编辑器未选中工具时，按住头像 / 名词 / 技能 / 备注卡直接拖拽摆放位置，连线实时跟随重画
选中工具后短按执行工具操作，长按约半秒仍可拖拽卡片，再次点击已亮起的工具取消
拖拽卡片至右上角红色删除桶，红桶亮起红框后松开即删除该节点

| | |
| :-: | :-: |
| <a href="docs/images/annotated/g8-sed-drag.png"><img src="docs/images/annotated/g8-sed-drag.png" alt="体系编辑器未选工具时按住卡片直接拖动"></a> | <a href="docs/images/annotated/g9-sed-trash.png"><img src="docs/images/annotated/g9-sed-trash.png" alt="把卡片拖到红桶上亮红框后松手删除"></a> |

## 四、设置
未导入仓库时点击「拥有」相关按钮，飘窗提示前往：设置 → 仓库数据 → 导入仓库
「精灵资料」显示上次更新时间（月日），点「更新」刷新巅峰池 ban 位与竞技点规则，并下载最新图鉴、技能、魂印资料
设置页底部中间圆钮为加入 QQ 群入口，群号可一键复制
「从仓库更新」点击后直接开始更新，不再弹预览确认框；体系/阵容同名跳过，相似定位/对策卡/定位合并远端新增内容并保留本机独有内容，失败条目自动重试一次

## 五、导入、导出与数据备份
精灵详情「导入」仅接受精灵资料 .json，不能导入精灵「导出」生成的 zip
精灵详情「导出」生成「精灵名 序号.zip」，打包个人备注、定位、分类、重点技能、种族值重点、相似定位、对策卡，不含拥有状态、PVP 库归属、星级
阵容、体系的「导入 / 导出」均为单个 .json，可直接导回，同编号导入会先询问是否覆盖
数据均保存在本机，清除应用数据或存储会全部丢失，换机前先导出备份

## 六、致谢与交流

### 资料与数据致谢

图鉴里的数据、立绘图标和评级参考，离不开以下开源项目、资料站和朋友们的付出：

- [SeerAPI/seerapi](https://github.com/SeerAPI/seerapi)：精灵图鉴、技能、魂印等结构化数据与 API
- [SeerAPI/seer-unity-assets](https://github.com/SeerAPI/seer-unity-assets)：立绘、头像、技能与魂印图标等静态资源
- [BWIKI 赛尔号](https://wiki.biligame.com/seer/)：精灵资料与技能文本
- [坚果](https://github.com/Nattsu39)：数据爬取
- [聿聿](https://github.com/WhY15w)：数据爬取、友情链接
- B站 UP 主「颤于不是鳝鱼」及相关吧友：强度评级参考

### 加入 QQ 群交流

想交流阵容搭配、补充图鉴数据、反馈问题，欢迎加入 QQ 群：**709494668**（丰富图鉴数据与体验，欢迎加入）。


点群号右边那个**小方块图标**就能一键复制群号，然后去 QQ 里搜索粘贴加群即可。点「关闭」或右上角 `×` 收起卡片。