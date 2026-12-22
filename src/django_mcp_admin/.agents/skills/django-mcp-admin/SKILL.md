---
name: django-mcp-admin
description: Install, configure and document django-mcp-admin, which exposes the Django admin as an MCP server. Use when adding django-mcp-admin to a Django project, setting up its URLs, OAuth or access tokens, restricting what it exposes, or improving the model, field and admin metadata (docstrings, verbose_name, help_text, choices, action and column descriptions) that MCP clients see.
---

# django-mcp-admin

django-mcp-admin serves the Django admin as an MCP server. Every tool goes through the `AdminSite` and
`ModelAdmin` permission hooks, and the tool descriptions and JSON Schemas are built from the metadata the
project already declares for the admin. Full reference: the
[README](https://github.com/gabrielbchaves/django-mcp-admin#readme).

## 1. Install and configure

1. `pip install django-mcp-admin` (or `uv add django-mcp-admin`). Requires Python 3.12+, Django 5.2+ and
   `django.contrib.admin`.
2. Add `"django_mcp_admin"` to `INSTALLED_APPS` and run `python manage.py migrate`.
3. In the root `urls.py`, add the MCP URLs **before** the admin URLs:

   ```python
   from django_mcp_admin.urls import mcp_urls

   urlpatterns = [
       *mcp_urls(),  # /admin/mcp; custom site: mcp_urls("partner-admin/mcp", partner_site)
       path("admin/", admin.site.urls),
   ]
   ```

4. Authentication ([README: Authentication](https://github.com/gabrielbchaves/django-mcp-admin#authentication)):
   - The admin session works out of the box (CSRF-checked like a form post).
   - For MCP clients, add `"django_mcp_admin.backends.AccessTokenBackend"` to `AUTHENTICATION_BACKENDS` after
     `ModelBackend`. That enables OAuth 2.1 discovery for clients such as Claude Code and the
     `create_mcp_token` management command for static bearer tokens. Read tokens from environment variables
     in client config (`"Authorization": "Bearer ${DJANGO_MCP_ADMIN_TOKEN}"`); never commit them.
5. Optional settings go in the `DJANGO_MCP_ADMIN` dict
   ([README: Settings reference](https://github.com/gabrielbchaves/django-mcp-admin#settings-reference)):
   `INSTRUCTIONS`, `EXCLUDE_MODELS`, `EXCLUDE_TOOLS`, `TOOL_MODE`, `OUTPUT_SCHEMA`, `ALLOWED_ORIGINS`, ...
6. Restrict exposure with permissions first, then `EXCLUDE_MODELS`, `EXCLUDE_TOOLS` or
   `ModelAdmin.mcp_has_permission(request, tool, obj=None)`
   ([README: Restricting what MCP exposes](https://github.com/gabrielbchaves/django-mcp-admin#restricting-what-mcp-exposes)).
   Rules enforced only by overriding admin views (`change_view`, `add_view`, ...) are **not** applied: move them
   to `has_*_permission`, `get_queryset`, `get_readonly_fields` or `mcp_has_permission`.

Do not invent settings: check `src/django_mcp_admin/conf.py` or the README for the current list.

## 2. Make the admin self-describing (strongly recommended)

An agent only knows what the schemas and descriptions tell it. Every item below is read by the library and
shown to MCP clients; filling them in is the cheapest way to get correct tool calls.

| Source | Where it shows up |
|---|---|
| Model docstring | Model description in `describe_model`, `list_models` and the per-model tool descriptions (first paragraph as summary). The auto-generated `Model(id, ...)` docstring is ignored. |
| `Meta.verbose_name` / `verbose_name_plural` | Tool titles and descriptions (`List invoices`), inline titles. |
| Field `verbose_name` | Schema `title` of inputs, outputs and columns. |
| Field `help_text` (HTML stripped) | Schema `description` of inputs and outputs. Form field `help_text` / `label` overrides in a custom `ModelAdmin.form` win for inputs. |
| `choices` labels (model or form field, including `MultipleChoiceField` and PostgreSQL `ArrayField` base fields) | `oneOf` entries with `const` + `title`; an `ArrayField` is an array whose items use the base field schema, so give the base field choices and `help_text` too. |
| `Meta.ordering`, `unique_together`, `UniqueConstraint`, constraints | Model context in tool descriptions and `describe_model`. |
| `@admin.display(description=..., boolean=..., ordering=...)` on `list_display` callables | Column `label`, yes/no type and sortability. |
| `@admin.action(description=...)` (`%(verbose_name_plural)s` is interpolated) | Action `title` in `run_action` / `run_<model>_action`. |
| `list_filter` titles (`SimpleListFilter.title`, `lookups()` labels) | Filters and their choices in `describe_model` and the list tool schema. |
| `search_fields` + `search_help_text` | Description of the `search` argument. |
| `readonly_fields`, `editable=False`, view-only permission | `readOnly` with an `x-readonly-reason`. |
| `empty_value_display`, `date_hierarchy`, `list_per_page`, `autocomplete_fields` | `describe_model` output. |
| `DJANGO_MCP_ADMIN["INSTRUCTIONS"]` | Server instructions on `initialize`: domain rules ("Prefer drafts; never delete orders."). |

Example:

```python
class Invoice(models.Model):
    """An invoice sent to a customer.

    Paid invoices are immutable; cancel them with the `cancel` action instead of editing.
    """

    class Status(models.TextChoices):
        DRAFT = "draft", "Draft (not sent)"
        SENT = "sent", "Sent, awaiting payment"
        PAID = "paid", "Paid"

    number = models.CharField("invoice number", max_length=20, unique=True, help_text="Format INV-YYYY-NNNN.")
    status = models.CharField(max_length=10, choices=Status, default=Status.DRAFT)
    due_on = models.DateField(help_text="Payment due date; must be after the issue date.")

    class Meta:
        verbose_name = "invoice"
        verbose_name_plural = "invoices"
        ordering = ["-due_on"]


@admin.register(Invoice)
class InvoiceAdmin(admin.ModelAdmin):
    list_display = ["number", "status", "is_overdue"]
    list_filter = ["status"]
    search_fields = ["number", "customer__name"]
    search_help_text = "Search by invoice number or customer name."
    readonly_fields = ["number"]
    actions = ["cancel"]

    @admin.display(description="Overdue", boolean=True)
    def is_overdue(self, obj): ...

    @admin.action(description="Cancel selected %(verbose_name_plural)s")
    def cancel(self, request, queryset): ...
```

Checklist per exposed model:

- [ ] Docstring says what the model represents and its business rules (first paragraph = summary).
- [ ] `verbose_name` / `verbose_name_plural` set (grammatical, lowercase).
- [ ] Every non-obvious field has `help_text` with format, units, valid ranges or side effects.
- [ ] Choices have human labels that explain the state, not just repeat the value.
- [ ] Every `list_display` callable and admin action has a `description`.
- [ ] `search_help_text` says which fields `search` matches.
- [ ] Custom `SimpleListFilter`s have clear `title` and `lookups()` labels.
- [ ] Global rules that apply across models live in `INSTRUCTIONS`.

## 3. Verify

- Run `describe_model` (or `list_models`) through an MCP client, e.g. Claude Code with the URL in `.mcp.json`
  ([README: Client configuration](https://github.com/gabrielbchaves/django-mcp-admin#client-configuration)), and
  check that `description`, field `title`/`description`, choice titles, `columns`, filters, actions and
  `search_help_text` read well.
- In `per_model` mode, look at the `tools/list` descriptions of `list_*`, `create_*` and `update_*` tools.
- Log in as a user with limited permissions and confirm that hidden models and tools do not appear.
