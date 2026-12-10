from pydantic import BaseModel, Field

KIND_LABELS = {"assets": "素材", "accounts": "平台账号", "drafts": "草稿（作品）", "jobs": "发布记录"}


class KindReport(BaseModel):
    found: int = 0
    imported: int = 0
    already: int = 0
    """Brought in by an earlier run."""
    skipped: int = 0


class ImportReport(BaseModel):
    dry_run: bool
    kinds: dict[str, KindReport] = Field(default_factory=lambda: {k: KindReport() for k in KIND_LABELS})
    notes: list[str] = Field(default_factory=list)
    """Things the user should know, e.g. missing files or parts that were simplified."""
    left_behind: dict[str, int] = Field(default_factory=dict)

    def lines(self) -> list[str]:
        nothing_new = not any(r.imported for r in self.kinds.values())
        if self.dry_run:
            head = "预演（没有写入任何数据）"
        elif nothing_new:
            head = "没有新的内容需要导入"
        else:
            head = "导入完成"
        out = [head]
        for kind, label in KIND_LABELS.items():
            r = self.kinds[kind]
            verb = "将导入" if self.dry_run else "导入"
            parts = [f"{verb} {r.imported}"]
            if r.already:
                parts.append(f"之前已导入 {r.already}")
            if r.skipped:
                parts.append(f"跳过 {r.skipped}")
            out.append(f"  {label}：共 {r.found}，" + "，".join(parts))
        if self.left_behind:
            out.append("没有导入：")
            out.extend(f"  {label} {n} 项" for label, n in self.left_behind.items())
        if self.notes:
            out.append("说明：")
            out.extend(f"  - {note}" for note in self.notes)
        return out
