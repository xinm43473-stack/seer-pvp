# references/lineups

一个阵容一个文件，目录里没有合集快照。

## 文件

| 文件 | 内容 |
|---|---|
| `<阵容名>.json` | 单个阵容：`$schema: seer-lineup/1`、`id`、`name`、`slots`（12 格）、`bench`（8 格，2 行 × 4 列）、`updated_at` |
| `_index.json` | 只放列表顺序 `order` 和当前选中 `selected`，不复制任何阵容内容 |

`slots` / `bench` 里存精灵序号字符串，空位是 `null`。

## 读写方

- 页面：启动 `GET /api/lineups` 读全部文件；保存时逐个 `POST /api/lineup/<阵容名>.json`，再 `POST /api/lineups-index`；删阵容时 `DELETE /api/lineup/<阵容名>.json`
- 桌面版：`list_lineups` / `save_lineup` / `save_lineups_index` / `delete_lineup`，写程序旁 `lineups/`
- 构建：`scripts/rebuild_view.py` 只校验并汇报“几套 / 选中谁”，**不内联**进页面

## 约定

- 不要往这里放 `lineups.json` 之类的合集副本：页面只认单文件，合集放在磁盘上迟早会被当成最新状态读回去。
- 文件名就是阵容名；改名会写 `<新名>.json` 并删掉旧文件。内容里的 `id` 只是稳定身份，`_index.json` 仍按 `id` 排序和记选中项。
- 从别人电脑拷进来的 `<阵容名>.json` 如果不在 `_index.json` 里，默认排在列表最后；同 id 的文件不会互相覆盖，加载时会给后来那份换新 id。
- 删阵容时页面会同时删 `<阵容名>.json`；`_index.json` 的 `order` / `selected` 会跟着重写。

