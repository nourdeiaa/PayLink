"""Generate the Phase 2 ER diagram (PlantUML) from the SQLAlchemy models, so it can never drift.

    python tools/generate_er.py > docs/design/database-er-phase2.puml
"""

import app.models  # noqa: F401
from app.db import Base


def main() -> None:
    out = ["@startuml", "hide circle", "skinparam linetype ortho", ""]
    for table in Base.metadata.sorted_tables:
        out.append(f"entity {table.name} {{")
        for col in table.columns:
            mark = "*" if col.primary_key else " "
            kind = str(col.type).split("(")[0]
            fk = " <<FK>>" if col.foreign_keys else ""
            pk = " <<PK>>" if col.primary_key else ""
            out.append(f"  {mark} {col.name} : {kind}{pk}{fk}")
            if col.primary_key:
                out.append("  --")
        out.append("}")
        out.append("")
    for table in Base.metadata.sorted_tables:
        for col in table.columns:
            for fk in col.foreign_keys:
                many = "o{" if not col.unique else "o|"
                out.append(f"{fk.column.table.name} ||--{many} {table.name}")
    out.append("@enduml")
    print("\n".join(out))


if __name__ == "__main__":
    main()
