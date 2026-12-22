# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/automation_ai_models.py -- which AI models the "AI prompt" step can run on.
#
# T1760: the step was offered with nothing behind it. T2494: its fields "AI provider"
# and "Model" said "instance default" when empty, but the engine has no default: every
# step saved that way failed with "The AI provider type is missing". The list below is
# what the editor offers, and its first entry is the default, filled in on save.
#
# Read from the WORKSPACE record (`generative_ai_models_enabled`), so the answer is
# DYNAMIC: the day a key reaches the server the step un-greys itself with no deploy.


def models(br_j, res):
    """{provider: [model, ...]} of this workspace, without empty providers.
    None = could not be read (which is not the same as "there are none")."""
    try:
        ws_id = int(res.get("workspace_id") or 0)
        for w in (br_j("/api/workspaces/") or []) if ws_id else []:
            if int(w.get("id") or 0) == ws_id:
                per_type = w.get("generative_ai_models_enabled") or {}
                return {k: list(v) for k, v in per_type.items() if v}
    except Exception as exc:
        print(f"[T1760] ai models unknown: {exc}")
    return None


def editor_flags(br_j, res) -> dict:
    """What the editor needs. Unknown counts as available: a false "not configured"
    hides a step that works, which is worse than offering one that might not."""
    found = models(br_j, res)
    return {"aiAvailable": found is None or bool(found), "aiModels": found or {}}


def fill_model(br_j, res, service) -> None:
    """Complete an AI step saved without a provider or a model (changes `service`)."""
    if service.get("type") != "ai_agent":
        return
    if service.get("ai_generative_ai_type") and service.get("ai_generative_ai_model"):
        return
    found = models(br_j, res) or {}
    provider = service.get("ai_generative_ai_type") or next(iter(found), None)
    if provider in found:
        service["ai_generative_ai_type"] = provider
        service["ai_generative_ai_model"] = service.get("ai_generative_ai_model") or found[provider][0]
