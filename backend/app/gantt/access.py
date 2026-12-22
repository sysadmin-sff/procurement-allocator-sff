from app.auth.dependencies import require_module, require_role

require_gantt_view = require_module("gantt")
require_gantt_admin = require_role("admin")
