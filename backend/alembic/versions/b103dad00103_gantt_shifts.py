"""Independent rescheduled work blocks and their editable colour group."""

from alembic import op

revision = "b103dad00103"
down_revision = "a092dad00101"
branch_labels = depends_on = None

OLD = "'mount','concrete','dop_mount','dop_concrete'"
NEW = "'shift_mount','shift_concrete'"
GROUP_ID = "ba2c1edf-946f-4066-9db2-78cfe198b36a"
MEMBER_ID = "45703608-b91e-47f2-9a34-bf0324d172e4"


def kinds(values):
    op.drop_constraint("ck_gantt_works_kind", "gantt_works", type_="check")
    op.create_check_constraint("ck_gantt_works_kind", "gantt_works", f"kind IN ({values})")


def upgrade():
    kinds(f"{OLD},{NEW}")
    op.execute(f"""
        INSERT INTO gantt_status_groups
            (id, name, bg, fg, sort, role, hide_on_gantt, show_in_legend)
        SELECT '{GROUP_ID}', 'Работы по переносу', '#00796B', '#FFFFFF',
               COALESCE(MAX(sort), 0) + 1, 'normal', false, true
        FROM gantt_status_groups
    """)
    op.execute(f"""
        INSERT INTO gantt_status_group_members (id, group_id, status_norm, status_label)
        VALUES ('{MEMBER_ID}', '{GROUP_ID}', 'работы по переносу', 'Работы по переносу')
        ON CONFLICT (status_norm) DO NOTHING
    """)


def downgrade():
    op.execute(f"DELETE FROM gantt_works WHERE kind IN ({NEW})")
    kinds(OLD)
    op.execute(f"DELETE FROM gantt_status_group_members WHERE id = '{MEMBER_ID}'")
    op.execute(f"DELETE FROM gantt_status_groups WHERE id = '{GROUP_ID}'")
