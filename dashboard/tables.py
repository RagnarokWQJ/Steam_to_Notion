"""Additive A–F setup. No business page updates, no sync imports and no template operations."""

from copy import deepcopy
import json
from pathlib import Path
import re
from urllib.parse import unquote

from notion import Rejected, page_parent, query_rows, text
from schema import (CATEGORIES, CATEGORY_ICONS, OPTIONS, TABLES,
                    category_property, fields, properties, validate)


STATE = Path(__file__).resolve().parents[1] / ".steam_sync_state" / "dashboard"
ORDER = "EACDBF"
DEPENDENT = {"A": {"成就标签"}, "D": {"距今期数", "时长占比"}, "E": {"距今期数", "周期摘要"}}
OLD_NAMES = {"A": {"难度": "难度评分", "截图": "精彩截图"}, "B": {"往年同日": "往日回忆", "往年同期": "那年此时"},
             "E": {"周期摘要": "年度摘要"}}


def formula_text(expression):
    # Notion may reflow an expression. Preserve all spaces inside display strings.
    return re.sub(r'"(?:[^"\\]|\\.)*"|\s+', lambda m: m[0] if m[0].startswith('"') else "", expression or "")


def is_selection(prop, game_id):
    rel = prop.get("relation", {})
    return (prop.get("type") == "relation" and rel.get("type") == "single_property"
            and rel.get("data_source_id") == game_id and rel.get("limit") is None)


def read_schema(notion, source_id, database=None):
    source = notion.get("data_sources/" + source_id)
    if (source.get("id") != source_id or source.get("in_trash") or source.get("archived")
            or source.get("parent", {}).get("type") == "data_source_id"
            or (database and source.get("parent", {}).get("database_id") != database)):
        raise ValueError("数据源身份、所在数据库或可用状态不符，请核对原表。")
    props = source["properties"]
    if not props or any(not prop.get("id") or not prop.get("type") for prop in props.values()):
        raise ValueError("未能读到完整的属性 ID 和类型。")
    return deepcopy(props)


def check_pair(a, f, ids):
    left = a["游戏类别"]
    rel = left.get("relation", {})
    back = rel.get("dual_property", {})
    name = back.get("synced_property_name")
    right = f.get(name, {})
    opposite = right.get("relation", {})
    forward = opposite.get("dual_property", {})
    if (not name or left.get("type") != "relation" or right.get("type") != "relation"
            or rel.get("data_source_id") != ids["F"] or opposite.get("data_source_id") != ids["A"]
            or rel.get("type") != "dual_property" or opposite.get("type") != "dual_property"
            or rel.get("limit") is not None or opposite.get("limit") is not None
            or not right.get("id") or not left.get("id")
            or unquote(back.get("synced_property_id") or "") != unquote(right["id"])
            or unquote(forward.get("synced_property_id") or "") != unquote(left["id"])
            or forward.get("synced_property_name") != "游戏类别"):
        raise ValueError("A ↔ F 目标、反向属性名、属性 ID 或关联数量限制不符。请核对两端授权与原关联。")
    return name, right["id"]


def read_categories(notion, source_id):
    rows = {}
    for row in query_rows(notion, source_id, ["title"]):
        parent = row.get("parent", {})
        if (parent.get("data_source_id") != source_id or not row.get("id") or row["id"] in rows
                or row.get("in_trash") or row.get("archived")):
            raise ValueError("类别页来源不符或分页重复。")
        title = row["properties"]["类别名"]["title"]
        rows[row["id"]] = "".join(part["plain_text"] for part in title).strip()
    return rows


def existing_options(name, options):
    values = {opt["name"].strip().casefold() for opt in options}
    if name == "平台":
        # Leave existing platform choices and page values untouched.
        for old, short in (("switch", "ns"), ("playstation", "ps")):
            if old in values:
                values.add(short)
    return values


def option_update(name, prop):
    """Keep every original option by ID. An omitted option would be deleted by Notion."""
    kind = prop["type"]
    options = prop[kind]["options"]
    if any(not opt.get("id") or not opt.get("name") for opt in options):
        raise ValueError(f"{name} 的原选项不完整。")
    existing = existing_options(name, options)
    missing = [s for s in OPTIONS[name] if s.casefold() not in existing]
    if not missing:
        return {}, []
    if len(options) + len(missing) > 1000:
        raise ValueError(f"{name} 的合并选项超过单次限制，保留原设置。")
    keep = [{"id": opt["id"]} for opt in options]
    return {kind: {"options": keep + [{"name": s} for s in missing]}}, missing


def base_spec(key, ids):
    # Add the optional date separately so a refusal cannot block the core A schema.
    return {name: prop for name, prop in properties(key, ids).items()
            if "formula" not in prop and name not in ("类别精选", "全成就日期")}


class TableSetup:
    def __init__(self, notion, parent, mode, ids=None, state_dir=None):
        if mode not in ("new", "upgrade"):
            raise ValueError("只有 new 和 upgrade 可以建表或增补。")
        ids = dict(ids or {})
        if mode == "upgrade" and (set(ids) != set("ABCDE") or len(set(ids.values())) != 5):
            raise ValueError("增补需要五个不同的原数据源 ID。")
        if mode == "new" and ids:
            raise ValueError("全新安装不接收已有数据源。")
        self.notion, self.parent, self.mode = notion, parent, mode
        self.path = Path(state_dir or STATE) / f"{mode}-{ids.get('A', parent)}.json"
        scope = {"mode": mode, "parent": parent, "sources": ids}
        if self.path.exists():
            self.state = json.loads(self.path.read_text(encoding="utf-8"))
            if self.state["scope"] != scope:
                raise ValueError("安装位置或原表与上次记录不符，请使用原来的页面和数据源。")
        else:
            self.state = {"scope": scope, "ids": dict(ids), "databases": {}, "seeds": {}, "pending": None}
        self.ids = self.state["ids"]

    def save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.state, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(self.path)

    def create(self, operation, send):
        # Persist intent first. A timeout after commit is not permission to retry a POST.
        self.state["pending"] = operation
        self.save()
        try:
            return send()
        except Rejected:
            self.state["pending"] = None
            self.save()
            raise

    def recorded(self):
        self.state["pending"] = None
        self.save()

    def check_location(self):
        page = self.notion.get("pages/" + self.parent)
        if page.get("in_trash") or page.get("archived") or page.get("parent", {}).get("type") in ("database_id", "data_source_id"):
            raise ValueError("请选择普通页面。")
        blocks = self.notion.children(self.parent)
        center = self.state.get("center")
        if self.mode == "new":
            if not center:
                if any(b["type"] != "paragraph" or b["paragraph"]["rich_text"] or b.get("has_children")
                       for b in blocks):
                    raise ValueError("全新安装需要空白页。没有匹配的安装记录，不能凭标题接管已有页面。")
                return []
            if not any(b["id"] == center and b["type"] == "child_page" for b in blocks):
                raise ValueError("找不到原数据中心，禁止重建。")
            page = self.notion.get("pages/" + center)
            if page.get("in_trash") or page.get("archived") or page["parent"].get("page_id") != self.parent:
                raise ValueError("数据中心位置已变更。")
            blocks = self.notion.children(center)
        if (self.mode == "upgrade" and "F" not in self.ids
                and any(b["type"] != "child_database" and (b["type"] != "paragraph"
                        or b["paragraph"]["rich_text"] or b.get("has_children")) for b in blocks)):
            raise ValueError("请为 F 指定独立空白页，保留旧展板及正文。")
        return [b for b in blocks if b["type"] == "child_database"]

    def check_database(self, db_id, source_id):
        db = self.notion.get("databases/" + db_id)
        if (db.get("id") != db_id or db.get("in_trash") or db.get("archived")
                or db["parent"].get("page_id") != self.state.get("center", self.parent)
                or [s["id"] for s in db["data_sources"]] != [source_id]):
            raise ValueError("安装记录中的数据库位置或数据源已变更。")

    def recover_database(self, key, blocks):
        # A new, sole candidate under the recorded parent must also match the entire initial schema.
        dbs = [b for b in blocks if b["id"] not in self.state["databases"].values()]
        if len(dbs) != 1 or dbs[0]["child_database"]["title"] != TABLES[key][0]:
            raise ValueError(f"{key} 创建结果不明。请核对数据中心，不能重发创建。")
        db_id = dbs[0]["id"]
        db = self.notion.get("databases/" + db_id)
        if len(db.get("data_sources", [])) != 1:
            raise ValueError(f"{key} 创建结果无法唯一识别，保留现场。")
        source = db["data_sources"][0]["id"]
        self.check_database(db_id, source)
        actual = read_schema(self.notion, source, db_id)
        spec = base_spec(key, self.ids)
        if set(actual) != set(spec) or any(
                actual[n]["type"] not in p or actual[n].get("description") != p["description"] for n, p in spec.items()):
            raise ValueError(f"{key} 的创建结果与预期字段或说明不一致，保留现场。")
        if source in self.ids.values():
            raise ValueError("新数据源与已知表重复，保留现场。")
        self.check_written(key, {}, spec, actual)
        self.ids[key] = source
        self.state["databases"][key] = db_id
        self.state["pending"] = None

    def inspect(self):
        blocks = self.check_location()
        pending = self.state["pending"]
        if pending == "center":
            raise ValueError("数据中心创建结果未知，保留现有内容，不按标题重建。")
        if pending and pending.startswith("database:"):
            self.recover_database(pending[-1], blocks)
        self.schemas = {}
        self.messages, self.conflicts, self.changes = [], [], {}
        self.reverse = None
        self.categories = {}
        for key, db_id in self.state["databases"].items():
            if not any(b["id"] == db_id for b in blocks):
                raise ValueError(f"未找到已创建的 {key} 数据库，请检查权限。")
            self.check_database(db_id, self.ids[key])
        for key in "ABCDE":
            if key in self.ids:
                cols = read_schema(self.notion, self.ids[key], self.state["databases"].get(key))
                self.schemas[key] = cols
                try:
                    validate(key, cols, self.ids)
                except ValueError as error:
                    self.conflicts.append(str(error))
        a = self.schemas.get("A", {})
        link = a.get("游戏类别")
        if link:
            relation = link.get("relation", {})
            target = relation.get("data_source_id")
            if (self.mode == "new" and "F" not in self.state["databases"]):
                self.conflicts.append("A 已连到安装记录之外的类别库，new 不接管外部 F。")
            elif (relation.get("type") != "dual_property" or not target or target in [self.ids.get(k) for k in "ABCDE"]
                    or target != self.ids.get("F", target)):
                self.conflicts.append("A.游戏类别 不是指向独立 F 的原双向关联。")
            else:
                self.ids["F"] = target
        elif (self.state.get("linked") or pending == "link" or self.state.get("reverse")
              or ("F" in self.ids and "F" not in self.state["databases"])):
            self.conflicts.append("已建或正在创建的 A ↔ F 未读到，检查两端权限，不重复建边。")
        if "F" in self.ids:
            self.schemas["F"] = read_schema(self.notion, self.ids["F"], self.state["databases"].get("F"))
        f = self.schemas.get("F", {})
        if f and f.get("类别名", {}).get("type") != "title":
            self.conflicts.append("F 缺少标题「类别名」，请核对类别库身份。")
        if "类别精选" in f and not is_selection(f["类别精选"], self.ids["A"]):
            self.conflicts.append("F.类别精选 应单向指向 A、无限制，不能作为分类的反向列。")
        if link and f:
            try:
                self.reverse = check_pair(a, f, self.ids)
                name, prop_id = self.reverse
                pair = [unquote(a["游戏类别"]["id"]), unquote(prop_id)]
                if self.state.get("pair", pair) != pair:
                    self.conflicts.append("类别关联属性 ID 与安装记录不同，保留现场。")
                if name != "关联游戏":
                    generated = self.state.get("reverse")
                    if ("关联游戏" in f or not generated or generated[0] != name
                            or unquote(generated[1]) != unquote(prop_id)):
                        self.conflicts.append("F 反向列名称冲突或归属未确认，保留原属性。")
                    else:
                        self.messages.append("待完成  将本次生成的反向列命名为「关联游戏」")
                else:
                    self.messages.append("复用  A.游戏类别 ↔ F.关联游戏，双向属性 ID 已核对")
            except ValueError as error:
                self.conflicts.append(str(error))
        elif not link:
            if any(n != "类别精选" and p.get("relation", {}).get("data_source_id") == self.ids.get("A")
                   for n, p in f.items()) or "关联游戏" in f:
                self.conflicts.append("F 已有指向 A 的列或同名反向列，不能再创建。")
            self.messages.append("新增  A.游戏类别 ↔ F.关联游戏（从 A 建一次）")
        for name, prop in a.items():
            rel = prop.get("relation", {})
            if name != "游戏类别" and (name.strip() == "游戏类别" or prop["id"] == "游戏类别"
                    or rel.get("dual_property", {}).get("synced_property_name") == "关联游戏"
                    or ("F" in self.ids and rel.get("data_source_id") == self.ids["F"])):
                self.conflicts.append(f"A.{name} 可能是原类别关联，请先核对，勿重复建边。")
        for name, prop in f.items():
            if name == "类别精选":
                continue
            if ((name.strip() == "关联游戏" and name != "关联游戏")
                    or (link and name != link.get("relation", {}).get("dual_property", {}).get("synced_property_name")
                        and prop.get("relation", {}).get("data_source_id") == self.ids.get("A"))):
                self.conflicts.append(f"F.{name} 可能是另一条类别关联，保留原属性。")
        for b in blocks:
            if b["id"] in self.state["databases"].values():
                continue
            if self.mode == "new" or "F" not in self.ids:
                self.conflicts.append("安装位置有未确认归属的数据库。请核对 F 和原关联，使用独立空页放置新表。")
                break
        self.review = "评价" if "简评" not in a and a.get("评价", {}).get("type") == "rich_text" else "简评"
        if self.review == "评价":
            self.messages.append("复用  A.评价 映射为简评，保留原列名")
        for name in ("常玩老友", "排序标识"):
            if name in a:
                self.messages.append(f"保留  A.{name} 已退出标准字段，先检查随机数和视图引用，再手动整理")
        self.messages.append("手选关联仅有 A.游戏类别、F.类别精选。F.关联游戏自动联动，六条同步关联勿手改。")
        for key in ORDER:
            self.diff_columns(key)
        if "F" in self.ids and "F" not in self.state["databases"]:
            self.messages.append("保留  已有关联指向的 F，不重新预置类别")
        elif self.state.get("seed_complete"):
            self.messages.append("保留  类别首次预置已结束，不补回删除或改名的类别")
        elif not self.conflicts:
            self.inspect_seeds()
        return deepcopy((self.schemas, self.changes, self.categories, self.messages, self.conflicts))

    def diff_columns(self, key):
        cols = self.schemas.get(key, {})
        targets = {k: self.ids.get(k, k) for k in TABLES}
        spec = properties(key, targets, self.review)
        definitions = fields(key)
        changes = self.changes[key] = {}
        if not cols:
            self.messages.append(f"新建  {key} {TABLES[key][0]}")
        reused, added = [], []
        full_date = self.schemas.get("A", {}).get("全成就日期")
        for name, prop in spec.items():
            kind = next(iter(prop))
            old = cols.get(name)
            if key == "A" and name in ("FullAchievementYear", "FullAchievementMonth") and old and old["type"] != kind:
                self.messages.append(f"保留  A.{name} 类型不同，跳过可选全成就年月公式")
                continue
            if full_date and full_date["type"] != "date" and (
                    (key == "A" and name == "全成就日期") or 'prop("全成就日期")' in prop.get("formula", {}).get("expression", "")):
                self.messages.append(f"保留  A.全成就日期 类型不符，跳过 {key}.{name}，不覆盖个人数据")
                continue
            if key == "F" and name == "类别摘要" and not old and full_date and full_date["type"] != "date":
                if any(n not in cols for n in ("已玩数", "通关数", "全成就数")):
                    self.messages.append("跳过  F.类别摘要 缺少依赖的类别统计，保留已有数据")
                    continue
            former = OLD_NAMES.get(key, {}).get(name)
            if former in cols:
                if old:
                    self.messages.append(f"核对  {key}.{former} 与 {key}.{name} 同时存在，保留两列，人工检查依赖")
                elif cols[former]["type"] == kind:
                    self.conflicts.append(f"{key}.{former} 请核对用途，原位改名为「{name}」后复查，避免重复建列。")
                    continue
            if not old:
                if cols and name in definitions and definitions[name][2] != "展板增补":
                    # validate() and the F title check report missing required properties.
                    continue
                elif cols and any(name.casefold() == k.strip().casefold() or name == p["id"] for k, p in cols.items()):
                    self.conflicts.append(f"{key}.{name} 与原列名称或属性 ID 冲突。")
                else:
                    added.append(name)
                    changes[name] = prop
            elif key == "A" and name == "状态" and old["type"] == "status":
                reused.append("状态（原生状态，保留分组和选项）")
            elif old["type"] != kind:
                self.conflicts.append(f"{key}.{name} 应为 {kind}，实际为 {old['type']}。")
            else:
                reused.append(name)
                if key == "A" and name in ("状态", "平台", "个人标签"):
                    try:
                        patch, missing = option_update(name, old)
                    except ValueError as error:
                        self.conflicts.append(str(error))
                        continue
                    if missing:
                        changes[name] = patch
                        self.messages.append(f"补选项  A.{name} 增加 {'、'.join(missing)}，原选项按 ID 全部保留")
                if kind == "formula" and formula_text(old[kind].get("expression")) != formula_text(prop[kind]["expression"]):
                    self.messages.append(f"核对  {key}.{name} 公式文本不同，保留原公式，请人工核对含义")
        if reused:
            self.messages.append(f"复用  {key}  " + "、".join(reused))
        if added:
            self.messages.append(f"新增  {key}  " + "、".join(added))

    def inspect_seeds(self):
        if "F" in self.ids:
            self.categories = read_categories(self.notion, self.ids["F"])
        pending = self.state["pending"]
        if pending and pending.startswith("seed:"):
            label = pending[5:]
            matches = [uid for uid, name in self.categories.items() if name == label]
            if len(matches) != 1 or matches[0] in self.state["seeds"].values():
                self.conflicts.append("预置类别创建结果不明确，保留现场，不重发。")
                return
            # The sole matching page is only skipped. Its contents are never patched.
            self.state["seeds"][label] = matches[0]
            self.state["pending"] = None
        missing = []
        for label in CATEGORIES:
            if label in self.state["seeds"]:
                continue
            if label in self.categories.values():
                self.conflicts.append(f"F 中已有未确认来源的「{label}」，停止预置，保留原页。")
            else:
                missing.append(label)
        if missing:
            self.messages.append("首次预置  " + "、".join(missing))

    def preview(self):
        self.snapshot = self.inspect()
        print("安装预览 · 未写入" if self.mode == "new" else "旧库增补预览 · 原记录、正文和旧展板保持不变")
        for line in self.messages:
            print(line)
        for line in self.conflicts:
            print("冲突 ", line)
        if self.conflicts:
            raise ValueError("存在冲突，本次不执行增补。")
        if self.mode == "upgrade" and "F" not in self.ids:
            print("未读到原类别关联。请在 A 原表确认没有被权限隐藏或改名的关联，再确认新建 F。")

    def make_databases(self):
        if self.mode == "new" and not self.state.get("center"):
            self.state["center"] = self.create("center", lambda: self.notion.create_page(self.parent, "数据中心", "🗄️"))
            self.recorded()
        for key in ORDER:
            if key in self.ids:
                continue
            body = {
                "parent": page_parent(self.state.get("center", self.parent)), "title": [text(TABLES[key][0])],
                "is_inline": False, "initial_data_source": {"properties": base_spec(key, self.ids)},
            }
            db = self.create("database:" + key, lambda: self.notion.request("POST", "databases", body))
            if len(db.get("data_sources", [])) != 1:
                raise ValueError("创建返回的数据源数量异常，请重新预览。")
            db_id = db["id"]
            source = db["data_sources"][0]["id"]
            if not db_id or not source or source in self.ids.values():
                raise ValueError("创建返回的数据源身份异常。")
            self.state["databases"][key] = db_id
            self.ids[key] = source
            self.recorded()
            self.check_database(db_id, source)
            cols = read_schema(self.notion, source, db_id)
            if key != "F":
                validate(key, cols, self.ids)
            self.check_written(key, {}, body["initial_data_source"]["properties"], cols)

    def check_written(self, key, before, changes, actual):
        for name, old in before.items():
            if actual.get(name, {}).get("id") != old["id"] or actual[name]["type"] != old["type"]:
                raise ValueError(f"{key}.{name} 的身份发生变化，停止安装。")
        for name, prop in changes.items():
            kind = next(iter(prop))
            if actual.get(name, {}).get("type") != kind:
                raise ValueError(f"{key}.{name} 写后未读到预期类型。")
            if kind == "formula" and not actual[name][kind].get("expression"):
                raise ValueError(f"{key}.{name} 的公式无法读回。")
            if key == "F" and name == "类别精选" and not is_selection(actual[name], self.ids["A"]):
                raise ValueError("F.类别精选 写后未读到指向 A 的无限制单向关联。")
            if kind in ("select", "multi_select"):
                opts = actual[name][kind]["options"]
                old = before.get(name, {}).get(kind, {}).get("options", [])
                for value in old:
                    if not any(all(item.get(k) == value.get(k) for k in ("id", "name", "color", "description"))
                               for item in opts):
                        raise ValueError(f"{key}.{name} 的旧选项未完整保留。")
                if not {v.casefold() for v in OPTIONS.get(name, [])} <= existing_options(name, opts):
                    raise ValueError(f"{key}.{name} 的选项不完整。")

    def unchanged(self, key):
        if read_schema(self.notion, self.ids[key]) != self.schemas[key]:
            raise ValueError(f"{key} 在预览后发生变化，请重新预览。")

    def add_columns(self, key, changes, *, optional=False):
        if not changes:
            return
        self.unchanged(key)
        try:
            self.notion.request("PATCH", "data_sources/" + self.ids[key], {"properties": changes})
        except Rejected as error:
            if not optional or error.status not in (400, 403):
                raise
            self.unchanged(key)
            print(f"跳过  {key} 可选展示或日期列，HTTP {error.status}：{'、'.join(changes)}")
            self.skipped.update((key, name) for name in changes)
            return
        after = read_schema(self.notion, self.ids[key])
        self.check_written(key, self.schemas[key], changes, after)
        self.schemas[key] = after

    def link_categories(self):
        self.unchanged("A")
        self.unchanged("F")
        if not self.reverse:
            if "游戏类别" in self.schemas["A"] or "关联游戏" in self.schemas["F"]:
                raise ValueError("已有同名列，不能创建第二条关联。")
            body = {"properties": {"游戏类别": category_property(self.ids["F"])}}
            result = self.create("link", lambda: self.notion.request("PATCH", "data_sources/" + self.ids["A"], body))
            left = result["properties"]["游戏类别"]
            dual = left["relation"]["dual_property"]
            self.state["reverse"] = [dual["synced_property_name"], dual["synced_property_id"]]
            self.recorded()
            for key in "AF":
                after = read_schema(self.notion, self.ids[key])
                self.check_written(key, self.schemas[key], {}, after)
                self.schemas[key] = after
        name, uid = check_pair(self.schemas["A"], self.schemas["F"], self.ids)
        if name != "关联游戏":
            generated = self.state.get("reverse")
            if (not generated or generated[0] != name or unquote(generated[1]) != unquote(uid)
                    or any(n != name and n.strip() == "关联游戏" for n in self.schemas["F"])
                    or (uid in self.schemas["F"] and uid != name)
                    or "关联游戏" in self.schemas["F"] or self.state.get("linked")):
                raise ValueError("反向属性归属不明，保留现状。")
            self.unchanged("F")
            # A rename accepts only the new name. With description, Notion expects a full schema.
            self.notion.request("PATCH", "data_sources/" + self.ids["F"],
                                {"properties": {uid: {"name": "关联游戏"}}})
            for key in "AF":
                self.schemas[key] = read_schema(self.notion, self.ids[key])
            label, back_id = check_pair(self.schemas["A"], self.schemas["F"], self.ids)
            if label != "关联游戏" or unquote(back_id) != unquote(uid):
                raise ValueError("反向属性读回不符，请稍后重新预览。")
        self.state["pair"] = [unquote(self.schemas["A"]["游戏类别"]["id"]), unquote(uid)]
        self.state["linked"] = True
        self.state.pop("reverse", None)
        self.recorded()

    def seed(self):
        if self.state.get("seed_complete") or "F" not in self.state["databases"]:
            return
        source = self.ids["F"]
        if read_categories(self.notion, source) != self.categories:
            raise ValueError("类别页在预览后有变化，请重新预览。")
        for label in CATEGORIES:
            if label in self.state["seeds"]:
                continue
            body = {"parent": {"type": "data_source_id", "data_source_id": source},
                    "icon": {"type": "emoji", "emoji": CATEGORY_ICONS[label]},
                    "properties": {"类别名": {"title": [text(label)]}}}
            page = self.create("seed:" + label, lambda: self.notion.request("POST", "pages", body))
            if (not page.get("id") or page["id"] in self.state["seeds"].values()
                    or page["parent"].get("data_source_id") != source):
                raise ValueError("无法核实类别页身份。")
            self.state["seeds"][label] = page["id"]
            self.recorded()
        rows = read_categories(self.notion, source)
        if not set(self.state["seeds"].values()) <= rows.keys():
            raise ValueError("部分预置页尚不可见，保留记录，稍后再核对。")
        self.state["seed_complete"] = True
        self.save()

    def apply(self, confirmation=None):
        if self.mode == "upgrade" and confirmation != "确认增补":
            raise ValueError("未确认增补，未写入。")
        if not hasattr(self, "snapshot") or self.inspect() != self.snapshot or self.conflicts:
            raise ValueError("未预览或预览后发生变化，停止写入。")
        self.save()
        self.make_databases()
        before = self.schemas
        self.inspect()
        if self.conflicts or any(self.schemas[key] != cols for key, cols in before.items()):
            raise ValueError("建表后发现冲突或原表变化，请重新预览。")
        self.skipped = set()
        date_column = self.changes["A"].pop("全成就日期", None)
        if date_column:
            self.add_columns("A", {"全成就日期": date_column}, optional=True)
        for key in "ABDEF":
            self.add_columns(key, {n: p for n, p in self.changes[key].items() if "formula" not in p})
        self.link_categories()
        summary = self.changes["F"].pop("类别摘要", None)
        for key in "ABDEF":
            date_formulas = {n: p for n, p in self.changes[key].items()
                             if 'prop("全成就日期")' in p.get("formula", {}).get("expression", "")}
            for dependent in (False, True):
                self.add_columns(key, {n: p for n, p in self.changes[key].items()
                                      if n not in date_formulas and "formula" in p
                                      and (n in DEPENDENT.get(key, set())) == dependent})
            if ("A", "全成就日期") in self.skipped:
                self.skipped.update((key, name) for name in date_formulas)
            else:
                self.add_columns(key, date_formulas, optional=True)
        # The three milestone counters may be missing when A's optional date is unavailable.
        if summary:
            if {"已玩数", "通关数", "全成就数"} <= self.schemas["F"].keys():
                self.add_columns("F", {"类别摘要": summary}, optional=True)
            else:
                self.skipped.add(("F", "类别摘要"))
                print("跳过  F.类别摘要 缺少依赖的类别统计。")
        self.seed()
        self.inspect()
        missing = {(key, name) for key, changes in self.changes.items() for name in changes}
        if self.conflicts or missing - self.skipped or not self.reverse or self.reverse[0] != "关联游戏":
            raise ValueError("仍有缺项或冲突，保留安装进度，请重新预览。")
        if missing:
            print("以下可选列尚未安装，其他列已核对：" + "、".join(f"{key}.{name}" for key, name in sorted(missing)))
        return dict(self.ids)
