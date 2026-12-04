"""Helpers that turn HTML form posts into the plain dicts services expect."""


def form_dict(form, *list_fields):
    data = {k: form.get(k) for k in form.keys()}
    for f in list_fields:
        data[f] = form.getlist(f)
    return data


def route_form(form):
    """Collects the ordered stop rows (stop_id[] / minutes[]) of the route editor."""
    data = form_dict(form)
    stop_ids = form.getlist("stop_id")
    minutes = form.getlist("minutes")
    data["stops"] = [{"stop_id": s, "minutes_from_prev": minutes[i] if i < len(minutes) else ""}
                     for i, s in enumerate(stop_ids) if s]
    data["is_loop"] = bool(form.get("is_loop"))
    return data
