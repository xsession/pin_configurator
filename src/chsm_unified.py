# SPDX-License-Identifier: Apache-2.0
"""Unified CHSM/statechart model and generators for Pin Configurator.

The original CHSM projects use an HTML/JavaScript drawing as the authoring
format and generate code from a hierarchical state-machine diagram.  This
module keeps that useful idea but exposes it as a small, explicit JSON IR that
can be edited by the Pin Configurator web UI, saved with the project, validated
in tests, and generated to multiple embedded-friendly targets without depending
on the legacy Eel GUI runtime.
"""

from __future__ import annotations

import json
import re
from copy import deepcopy
from dataclasses import dataclass
from typing import Any, Iterable

_IDENTIFIER_RE = re.compile(r"[^0-9A-Za-z_]+")
_RESERVED = {
    "auto", "break", "case", "char", "const", "continue", "default", "do",
    "double", "else", "enum", "extern", "float", "for", "goto", "if", "inline",
    "int", "long", "register", "restrict", "return", "short", "signed", "sizeof",
    "static", "struct", "switch", "typedef", "union", "unsigned", "void", "volatile",
    "while", "class", "def", "from", "import", "None", "True", "False", "async",
    "await", "new", "delete", "public", "private", "protected", "package",
}


@dataclass(frozen=True)
class ValidationFinding:
    severity: str
    code: str
    message: str
    target: str = "machine"

    def to_json(self) -> dict[str, str]:
        return {
            "severity": self.severity,
            "code": self.code,
            "message": self.message,
            "target": self.target,
        }


def safe_identifier(value: Any, prefix: str = "sm") -> str:
    """Return a deterministic C/Python/JS friendly identifier."""
    text = str(value or "").strip()
    text = _IDENTIFIER_RE.sub("_", text)
    text = re.sub(r"_+", "_", text).strip("_")
    if not text:
        text = prefix
    if text[0].isdigit():
        text = f"{prefix}_{text}"
    if text in _RESERVED:
        text = f"{text}_{prefix}"
    return text


def _as_list(value: Any) -> list[Any]:
    if value is None:
        return []
    if isinstance(value, list):
        return value
    return [value]


def _string_list(value: Any) -> list[str]:
    return [str(item).strip() for item in _as_list(value) if str(item).strip()]


def _default_machine() -> dict[str, Any]:
    return {
        "version": 1,
        "name": "TrafficLightController",
        "description": "Generated sample hierarchical state machine.",
        "initial": "idle",
        "settings": {
            "dispatch": "run_to_completion",
            "queue": "single_consumer",
            "languageProfile": "embedded-c",
        },
        "states": [
            {"id": "idle", "name": "Idle", "type": "normal", "x": 120, "y": 120, "entry": "on_idle_entry", "exit": "on_idle_exit"},
            {"id": "active", "name": "Active", "type": "composite", "x": 340, "y": 100, "entry": "on_active_entry", "exit": "on_active_exit"},
            {"id": "green", "name": "Green", "parent": "active", "x": 380, "y": 170, "entry": "on_green_entry"},
            {"id": "yellow", "name": "Yellow", "parent": "active", "x": 380, "y": 280, "entry": "on_yellow_entry"},
            {"id": "red", "name": "Red", "parent": "active", "x": 380, "y": 390, "entry": "on_red_entry"},
        ],
        "transitions": [
            {"id": "t_start", "source": "idle", "target": "green", "event": "START", "action": "start_timer"},
            {"id": "t_next_green", "source": "green", "target": "yellow", "event": "TIMER", "guard": "timer_elapsed", "action": "set_yellow"},
            {"id": "t_next_yellow", "source": "yellow", "target": "red", "event": "TIMER", "guard": "timer_elapsed", "action": "set_red"},
            {"id": "t_next_red", "source": "red", "target": "green", "event": "TIMER", "guard": "timer_elapsed", "action": "set_green"},
            {"id": "t_stop", "source": "active", "target": "idle", "event": "STOP", "action": "stop_timer"},
        ],
    }


def sample_machine() -> dict[str, Any]:
    return normalize_machine(_default_machine())


def normalize_machine(machine: dict[str, Any] | None) -> dict[str, Any]:
    """Normalize external CHSM-ish JSON into the shared Pin Configurator IR."""
    raw = deepcopy(machine or _default_machine())
    if "stateMachine" in raw and isinstance(raw["stateMachine"], dict):
        raw = raw["stateMachine"]

    states = []
    seen_states: set[str] = set()
    for index, state in enumerate(_as_list(raw.get("states"))):
        if not isinstance(state, dict):
            continue
        state_id = safe_identifier(state.get("id") or state.get("name") or f"state_{index}", "state")
        if state_id in seen_states:
            state_id = f"{state_id}_{index}"
        seen_states.add(state_id)
        states.append({
            "id": state_id,
            "name": str(state.get("name") or state_id).strip() or state_id,
            "type": str(state.get("type") or "normal").strip() or "normal",
            "parent": safe_identifier(state.get("parent"), "state") if state.get("parent") else "",
            "entry": safe_identifier(state.get("entry"), "hook") if state.get("entry") else "",
            "exit": safe_identifier(state.get("exit"), "hook") if state.get("exit") else "",
            "do": safe_identifier(state.get("do") or state.get("during"), "hook") if (state.get("do") or state.get("during")) else "",
            "defer": _string_list(state.get("defer")),
            "notes": str(state.get("notes") or state.get("comment") or ""),
            "x": int(float(state.get("x", 80 + index * 120))) if str(state.get("x", "")).replace(".", "", 1).replace("-", "", 1).isdigit() else 80 + index * 120,
            "y": int(float(state.get("y", 90 + index * 40))) if str(state.get("y", "")).replace(".", "", 1).replace("-", "", 1).isdigit() else 90 + index * 40,
            "width": int(float(state.get("width", 150))) if str(state.get("width", "")).replace(".", "", 1).isdigit() else 150,
            "height": int(float(state.get("height", 72))) if str(state.get("height", "")).replace(".", "", 1).isdigit() else 72,
        })

    if not states:
        states = deepcopy(_default_machine()["states"])

    state_ids = {s["id"] for s in states}
    transitions = []
    seen_transitions: set[str] = set()
    for index, transition in enumerate(_as_list(raw.get("transitions"))):
        if not isinstance(transition, dict):
            continue
        transition_id = safe_identifier(transition.get("id") or f"t_{index}", "transition")
        if transition_id in seen_transitions:
            transition_id = f"{transition_id}_{index}"
        seen_transitions.add(transition_id)
        source = safe_identifier(transition.get("source"), "state") if transition.get("source") else ""
        target = safe_identifier(transition.get("target"), "state") if transition.get("target") else source
        transitions.append({
            "id": transition_id,
            "source": source,
            "target": target,
            "event": safe_identifier(transition.get("event") or transition.get("trigger") or "EVT", "event").upper(),
            "guard": safe_identifier(transition.get("guard"), "guard") if transition.get("guard") else "",
            "action": safe_identifier(transition.get("action"), "action") if transition.get("action") else "",
            "internal": bool(transition.get("internal") or target == source),
            "defer": bool(transition.get("defer") or transition.get("deferred")),
            "notes": str(transition.get("notes") or transition.get("comment") or ""),
        })

    if not transitions:
        default_transitions = deepcopy(_default_machine()["transitions"])
        transitions = normalize_machine({"states": states, "transitions": default_transitions})["transitions"]

    initial = safe_identifier(raw.get("initial") or states[0]["id"], "state")
    if initial not in state_ids:
        initial = states[0]["id"]

    events = sorted({transition["event"] for transition in transitions if transition.get("event")})
    hooks = sorted({hook for state in states for hook in [state.get("entry"), state.get("exit"), state.get("do")] if hook} |
                   {hook for transition in transitions for hook in [transition.get("guard"), transition.get("action")] if hook})

    return {
        "version": int(raw.get("version") or 1),
        "name": safe_identifier(raw.get("name") or raw.get("machine") or "StateMachine", "sm"),
        "displayName": str(raw.get("displayName") or raw.get("name") or "State Machine"),
        "description": str(raw.get("description") or ""),
        "initial": initial,
        "settings": dict(raw.get("settings") or {}),
        "states": states,
        "transitions": transitions,
        "events": events,
        "hooks": hooks,
    }


def _children_by_parent(machine: dict[str, Any]) -> dict[str, list[str]]:
    children: dict[str, list[str]] = {}
    for state in machine["states"]:
        parent = state.get("parent") or ""
        children.setdefault(parent, []).append(state["id"])
    return children


def _descendants(children: dict[str, list[str]], state_id: str) -> set[str]:
    found: set[str] = set()
    stack = list(children.get(state_id, []))
    while stack:
        item = stack.pop()
        if item in found:
            continue
        found.add(item)
        stack.extend(children.get(item, []))
    return found


def _expanded_transition_sources(machine: dict[str, Any], transition: dict[str, Any]) -> set[str]:
    children = _children_by_parent(machine)
    source = transition.get("source", "")
    return {source} | _descendants(children, source)


def validate_machine(machine: dict[str, Any]) -> list[dict[str, str]]:
    machine = normalize_machine(machine)
    findings: list[ValidationFinding] = []
    states = machine["states"]
    transitions = machine["transitions"]
    state_ids = [state["id"] for state in states]
    state_id_set = set(state_ids)

    if not states:
        findings.append(ValidationFinding("error", "NO_STATES", "The machine has no states."))
    if machine.get("initial") not in state_id_set:
        findings.append(ValidationFinding("error", "BAD_INITIAL", "Initial state does not reference an existing state.", "initial"))

    for state in states:
        parent = state.get("parent") or ""
        if parent and parent not in state_id_set:
            findings.append(ValidationFinding("error", "BAD_PARENT", f"State {state['id']} references missing parent {parent}.", state["id"]))
        for key in ["entry", "exit", "do"]:
            hook = state.get(key) or ""
            if hook and safe_identifier(hook, "hook") != hook:
                findings.append(ValidationFinding("warning", "UNSAFE_HOOK", f"State {state['id']} has an unsafe {key} hook name.", state["id"]))

    for state in states:
        seen: set[str] = set()
        current = state.get("parent") or ""
        while current:
            if current in seen or current == state["id"]:
                findings.append(ValidationFinding("error", "PARENT_CYCLE", f"Hierarchy cycle detected at {state['id']}.", state["id"]))
                break
            seen.add(current)
            current_state = next((item for item in states if item["id"] == current), None)
            current = current_state.get("parent") if current_state else ""

    conflict_keys: dict[tuple[str, str], list[str]] = {}
    for transition in transitions:
        source = transition.get("source") or ""
        target = transition.get("target") or ""
        event = transition.get("event") or ""
        if source not in state_id_set:
            findings.append(ValidationFinding("error", "BAD_TRANSITION_SOURCE", f"Transition {transition['id']} references missing source {source}.", transition["id"]))
        if target not in state_id_set:
            findings.append(ValidationFinding("error", "BAD_TRANSITION_TARGET", f"Transition {transition['id']} references missing target {target}.", transition["id"]))
        if not event:
            findings.append(ValidationFinding("error", "MISSING_EVENT", f"Transition {transition['id']} has no event.", transition["id"]))
        if not transition.get("guard"):
            conflict_keys.setdefault((source, event), []).append(transition["id"])
        if transition.get("guard") and safe_identifier(transition["guard"], "guard") != transition["guard"]:
            findings.append(ValidationFinding("warning", "UNSAFE_GUARD", f"Transition {transition['id']} guard name should be a symbol.", transition["id"]))
        if transition.get("action") and safe_identifier(transition["action"], "action") != transition["action"]:
            findings.append(ValidationFinding("warning", "UNSAFE_ACTION", f"Transition {transition['id']} action name should be a symbol.", transition["id"]))

    for (source, event), ids in conflict_keys.items():
        if source and event and len(ids) > 1:
            findings.append(ValidationFinding("warning", "TRANSITION_CONFLICT", f"{source} has {len(ids)} unguarded transitions for {event}.", source))

    reachable = {machine["initial"]}
    changed = True
    while changed:
        changed = False
        for transition in transitions:
            expanded = _expanded_transition_sources(machine, transition)
            if expanded & reachable and transition.get("target") in state_id_set and transition["target"] not in reachable:
                reachable.add(transition["target"])
                changed = True
    for state in states:
        if state["id"] not in reachable and state.get("type") != "composite":
            findings.append(ValidationFinding("warning", "UNREACHABLE_STATE", f"State {state['id']} is not reachable from the initial state.", state["id"]))

    outgoing = {transition.get("source") for transition in transitions}
    for state in states:
        if state.get("type") not in {"final", "terminal", "composite"} and state["id"] not in outgoing:
            findings.append(ValidationFinding("info", "DEAD_END_STATE", f"State {state['id']} has no outgoing transition.", state["id"]))

    return [finding.to_json() for finding in findings]


def _enum_name(prefix: str, name: str) -> str:
    return f"{prefix}_{safe_identifier(name, prefix).upper()}"


def _c_comment(text: str) -> str:
    text = str(text or "").replace("*/", "* /")
    return f"/* {text} */" if text else ""


def _guard_hooks(machine: dict[str, Any]) -> set[str]:
    return {transition.get("guard", "") for transition in machine["transitions"] if transition.get("guard")}


def _transition_records(machine: dict[str, Any]) -> list[dict[str, Any]]:
    records = []
    for transition in machine["transitions"]:
        item = deepcopy(transition)
        item["sources"] = sorted(_expanded_transition_sources(machine, transition))
        records.append(item)
    return records


def _generate_c_header(machine: dict[str, Any]) -> str:
    name = safe_identifier(machine["name"], "sm")
    guard = f"{name.upper()}_H"
    state_enum = "\n".join(f"    {_enum_name(name + '_STATE', s['id'])}," for s in machine["states"])
    event_enum = "\n".join(f"    {_enum_name(name + '_EVT', e)}," for e in machine["events"])
    guard_hooks = _guard_hooks(machine)
    hooks = []
    for hook in machine["hooks"]:
        hooks.append(f"{'bool' if hook in guard_hooks else 'void'} {hook}(void);")
    hooks_text = "\n".join(hooks) or "/* no user hooks */"
    return f"""#ifndef {guard}\n#define {guard}\n\n#include <stdbool.h>\n#include <stdint.h>\n\ntypedef enum {{\n{state_enum}\n}} {name}_state_t;\n\ntypedef enum {{\n{event_enum}\n}} {name}_event_t;\n\ntypedef struct {{\n    {name}_state_t state;\n}} {name}_t;\n\nvoid {name}_init({name}_t *ctx);\nbool {name}_dispatch({name}_t *ctx, {name}_event_t event);\nconst char *{name}_state_name({name}_state_t state);\n\n/* Application hook declarations generated from entry/exit/guard/action fields. */\n{hooks_text}\n\n#endif /* {guard} */\n"""


def _hook_call(name: str, default: str = "") -> str:
    return f"        {name}();\n" if name else default


def _guard_expression(name: str) -> str:
    return f"{name}()" if name else "true"


def _generate_c_source(machine: dict[str, Any]) -> str:
    name = safe_identifier(machine["name"], "sm")
    state_by_id = {state["id"]: state for state in machine["states"]}
    enter_cases = []
    exit_cases = []
    name_cases = []
    for state in machine["states"]:
        enum = _enum_name(name + '_STATE', state["id"])
        enter_cases.append(f"    case {enum}:\n{_hook_call(state.get('entry', ''))}        break;")
        exit_cases.append(f"    case {enum}:\n{_hook_call(state.get('exit', ''))}        break;")
        name_cases.append(f"    case {enum}: return \"{state['id']}\";")

    transition_cases: list[str] = []
    for state in machine["states"]:
        lines = [f"    case {_enum_name(name + '_STATE', state['id'])}:"]
        state_transitions = []
        for transition in machine["transitions"]:
            if state["id"] in _expanded_transition_sources(machine, transition):
                state_transitions.append(transition)
        if not state_transitions:
            lines.append("        break;")
        for transition in state_transitions:
            target_enum = _enum_name(name + '_STATE', transition["target"])
            event_enum = _enum_name(name + '_EVT', transition["event"])
            comment = _c_comment(transition.get("notes"))
            if comment:
                lines.append(f"        {comment}")
            lines.append(f"        if (event == {event_enum} && {_guard_expression(transition.get('guard', ''))}) {{")
            if not transition.get("internal"):
                lines.append(f"            {name}_exit_state(ctx->state);")
            if transition.get("action"):
                lines.append(f"            {transition['action']}();")
            if not transition.get("internal"):
                lines.append(f"            ctx->state = {target_enum};")
                lines.append(f"            {name}_enter_state(ctx->state);")
            lines.append("            return true;")
            lines.append("        }")
        lines.append("        break;")
        transition_cases.append("\n".join(lines))

    initial_enum = _enum_name(name + '_STATE', machine["initial"])
    return f"""#include \"{name}.h\"\n\nstatic void {name}_enter_state({name}_state_t state)\n{{\n    switch (state) {{\n{chr(10).join(enter_cases)}\n    default: break;\n    }}\n}}\n\nstatic void {name}_exit_state({name}_state_t state)\n{{\n    switch (state) {{\n{chr(10).join(exit_cases)}\n    default: break;\n    }}\n}}\n\nvoid {name}_init({name}_t *ctx)\n{{\n    if (!ctx) return;\n    ctx->state = {initial_enum};\n    {name}_enter_state(ctx->state);\n}}\n\nbool {name}_dispatch({name}_t *ctx, {name}_event_t event)\n{{\n    if (!ctx) return false;\n    switch (ctx->state) {{\n{chr(10).join(transition_cases)}\n    default: break;\n    }}\n    return false;\n}}\n\nconst char *{name}_state_name({name}_state_t state)\n{{\n    switch (state) {{\n{chr(10).join(name_cases)}\n    default: return \"unknown\";\n    }}\n}}\n"""


def _generate_hooks_template(machine: dict[str, Any]) -> str:
    functions = []
    for hook in machine["hooks"]:
        is_guard = any(t.get("guard") == hook for t in machine["transitions"])
        ret = "bool" if is_guard else "void"
        body = "    return true;\n" if is_guard else "    /* TODO: implement */\n"
        functions.append(f"{ret} {hook}(void)\n{{\n{body}}}\n")
    return "#include <stdbool.h>\n\n" + ("\n".join(functions) if functions else "/* no hooks generated */\n")


def _generate_python(machine: dict[str, Any]) -> str:
    transitions = json.dumps(_transition_records(machine), indent=4)
    states = json.dumps([s["id"] for s in machine["states"]], indent=4)
    return f"""# Auto-generated from Pin Configurator CHSM editor.\n\nclass {safe_identifier(machine['name'], 'StateMachine')}:\n    STATES = {states}\n    TRANSITIONS = {transitions}\n\n    def __init__(self):\n        self.state = {machine['initial']!r}\n\n    def dispatch(self, event, hooks=None):\n        hooks = hooks or {{}}\n        for transition in self.TRANSITIONS:\n            if self.state not in transition.get('sources', [transition.get('source')]) or transition['event'] != event:\n                continue\n            guard = transition.get('guard')\n            if guard and not hooks.get(guard, lambda: True)():\n                continue\n            action = transition.get('action')\n            if action:\n                hooks.get(action, lambda: None)()\n            if not transition.get('internal'):\n                self.state = transition['target']\n            return True\n        return False\n"""


def _generate_js(machine: dict[str, Any]) -> str:
    transitions = json.dumps(_transition_records(machine), indent=2)
    return f"""// Auto-generated from Pin Configurator CHSM editor.\nexport class {safe_identifier(machine['name'], 'StateMachine')} {{\n  constructor(hooks = {{}}) {{\n    this.state = {json.dumps(machine['initial'])};\n    this.hooks = hooks;\n    this.transitions = {transitions};\n  }}\n\n  dispatch(event) {{\n    for (const transition of this.transitions) {{\n      const sources = transition.sources || [transition.source];\n      if (!sources.includes(this.state) || transition.event !== event) continue;\n      if (transition.guard && this.hooks[transition.guard] && !this.hooks[transition.guard]()) continue;\n      if (transition.action && this.hooks[transition.action]) this.hooks[transition.action]();\n      if (!transition.internal) this.state = transition.target;\n      return true;\n    }}\n    return false;\n  }}\n}}\n"""


def _generate_java(machine: dict[str, Any]) -> str:
    class_name = safe_identifier(machine["name"], "StateMachine")
    state_enum = ", ".join(_enum_name("STATE", state["id"]) for state in machine["states"])
    event_enum = ", ".join(_enum_name("EVT", event) for event in machine["events"])
    initial = _enum_name("STATE", machine["initial"])
    cases = []
    for transition in _transition_records(machine):
        target = _enum_name("STATE", transition["target"])
        event = _enum_name("EVT", transition["event"])
        source_checks = " || ".join(f"state == State.{_enum_name('STATE', source)}" for source in transition["sources"])
        cases.append(f"        if (({source_checks}) && event == Event.{event}) {{ state = State.{target}; return true; }}")
    return f"""public final class {class_name} {{\n    public enum State {{ {state_enum} }}\n    public enum Event {{ {event_enum} }}\n    private State state = State.{initial};\n\n    public State state() {{ return state; }}\n\n    public boolean dispatch(Event event) {{\n{chr(10).join(cases)}\n        return false;\n    }}\n}}\n"""

def _generate_arduino(machine: dict[str, Any]) -> str:
    name = safe_identifier(machine["name"], "sm")
    first_event = machine["events"][0] if machine["events"] else "EVT"
    return f"""#include <Arduino.h>\n#include \"{name}.h\"\n\n{name}_t machine;\n\nvoid setup() {{\n  Serial.begin(115200);\n  {name}_init(&machine);\n  Serial.println({name}_state_name(machine.state));\n}}\n\nvoid loop() {{\n  if (Serial.available()) {{\n    char c = (char)Serial.read();\n    if (c == 'n') {{\n      {name}_dispatch(&machine, {_enum_name(name + '_EVT', first_event)});\n      Serial.println({name}_state_name(machine.state));\n    }}\n  }}\n}}\n"""


def _has_hierarchy(machine: dict[str, Any]) -> bool:
    return any(bool(state.get("parent")) for state in machine["states"])


def _children(machine: dict[str, Any], state_id: str) -> list[dict[str, Any]]:
    return [state for state in machine["states"] if state.get("parent") == state_id]


def _has_initial_transitions(machine: dict[str, Any]) -> bool:
    return any(_children(machine, state["id"]) for state in machine["states"])


def _zephyr_state_enum(name: str, state_id: str) -> str:
    return _enum_name(name + "_ZEPHYR_STATE", state_id)


def _zephyr_event_enum(name: str, event_id: str) -> str:
    return _enum_name(name + "_ZEPHYR_EVT", event_id)


def _generate_zephyr_smf_header(machine: dict[str, Any]) -> str:
    name = safe_identifier(machine["name"], "sm")
    guard = f"{name.upper()}_ZEPHYR_SMF_H"
    event_enum = "\n".join(f"    {_zephyr_event_enum(name, event)}," for event in machine["events"])
    guard_hooks = _guard_hooks(machine)
    hooks = []
    for hook in machine["hooks"]:
        hooks.append(f"{'bool' if hook in guard_hooks else 'void'} {hook}(void);")
    hooks_text = "\n".join(hooks) or "/* no user hooks */"
    return f"""#ifndef {guard}\n#define {guard}\n\n#include <stdbool.h>\n#include <stdint.h>\n#include <zephyr/smf.h>\n\n#ifdef __cplusplus\nextern \"C\" {{\n#endif\n\ntypedef enum {{\n{event_enum}\n}} {name}_zephyr_event_t;\n\ntypedef struct {{\n    struct smf_ctx ctx;\n    {name}_zephyr_event_t event;\n}} {name}_zephyr_t;\n\nvoid {name}_zephyr_init({name}_zephyr_t *obj);\nint32_t {name}_zephyr_dispatch({name}_zephyr_t *obj, {name}_zephyr_event_t event);\nconst char *{name}_zephyr_state_name(const {name}_zephyr_t *obj);\n\n/* Application hook declarations generated from entry/exit/do/guard/action fields. */\n{hooks_text}\n\n#ifdef __cplusplus\n}}\n#endif\n\n#endif /* {guard} */\n"""


def _generate_zephyr_smf_source(machine: dict[str, Any]) -> str:
    name = safe_identifier(machine["name"], "sm")
    states = machine["states"]
    state_by_id = {state["id"]: state for state in states}
    children_map = _children_by_parent(machine)
    state_enum = "\n".join(f"    {_zephyr_state_enum(name, state['id'])}," for state in states)
    declarations: list[str] = [f"static const struct smf_state {name}_states[];"]
    functions: list[str] = []

    for state in states:
        sid = state["id"]
        entry_fn = f"{name}_{sid}_entry"
        run_fn = f"{name}_{sid}_run"
        exit_fn = f"{name}_{sid}_exit"
        entry_body = _hook_call(state.get("entry", ""), "        ARG_UNUSED(obj);\n")
        if state.get("entry"):
            entry_body = f"        ARG_UNUSED(obj);\n{_hook_call(state.get('entry', ''))}"
        exit_body = _hook_call(state.get("exit", ""), "        ARG_UNUSED(obj);\n")
        if state.get("exit"):
            exit_body = f"        ARG_UNUSED(obj);\n{_hook_call(state.get('exit', ''))}"
        functions.append(f"static void {entry_fn}(void *obj)\n{{\n{entry_body}}}\n")
        functions.append(f"static void {exit_fn}(void *obj)\n{{\n{exit_body}}}\n")
        lines = [f"static enum smf_state_result {run_fn}(void *obj)", "{", f"    {name}_zephyr_t *machine = ({name}_zephyr_t *)obj;"]
        if state.get("do"):
            lines.append(f"    {state['do']}();")
        state_transitions = [transition for transition in machine["transitions"] if transition.get("source") == sid]
        if state_transitions:
            lines.append("    switch (machine->event) {")
            for transition in state_transitions:
                event_enum = _zephyr_event_enum(name, transition["event"])
                target_enum = _zephyr_state_enum(name, transition["target"])
                lines.append(f"    case {event_enum}:")
                if transition.get("guard"):
                    lines.append(f"        if (!{transition['guard']}()) {{")
                    lines.append("            return SMF_EVENT_HANDLED;")
                    lines.append("        }")
                if transition.get("action"):
                    lines.append(f"        {transition['action']}();")
                if not transition.get("internal"):
                    lines.append(f"        smf_set_state(SMF_CTX(machine), &{name}_states[{target_enum}]);")
                lines.append("        return SMF_EVENT_HANDLED;")
            lines.append("    default:")
            lines.append("        break;")
            lines.append("    }")
        lines.append("    return SMF_EVENT_PROPAGATE;" if state.get("parent") else "    return SMF_EVENT_HANDLED;")
        lines.append("}")
        functions.append("\n".join(lines) + "\n")

    table_lines = [f"static const struct smf_state {name}_states[] = {{"]
    for state in states:
        sid = state["id"]
        parent = f"&{name}_states[{_zephyr_state_enum(name, state['parent'])}]" if state.get("parent") else "NULL"
        child_ids = children_map.get(sid, [])
        initial = f"&{name}_states[{_zephyr_state_enum(name, child_ids[0])}]" if child_ids else "NULL"
        table_lines.append(f"    [{_zephyr_state_enum(name, sid)}] = SMF_CREATE_STATE({name}_{sid}_entry, {name}_{sid}_run, {name}_{sid}_exit, {parent}, {initial}),")
    table_lines.append("};")

    name_cases = []
    for state in states:
        name_cases.append(f"    if (current == &{name}_states[{_zephyr_state_enum(name, state['id'])}]) return \"{state['id']}\";")

    initial_enum = _zephyr_state_enum(name, machine["initial"])
    return f"""#include \"{name}_smf.h\"\n\n#include <stddef.h>\n#include <zephyr/sys/util.h>\n\nenum {name}_zephyr_state_id {{\n{state_enum}\n}};\n\n{chr(10).join(declarations)}\n\n{chr(10).join(functions)}\n{chr(10).join(table_lines)}\n\nvoid {name}_zephyr_init({name}_zephyr_t *obj)\n{{\n    if (obj == NULL) {{\n        return;\n    }}\n    obj->event = 0;\n    smf_set_initial(SMF_CTX(obj), &{name}_states[{initial_enum}]);\n}}\n\nint32_t {name}_zephyr_dispatch({name}_zephyr_t *obj, {name}_zephyr_event_t event)\n{{\n    if (obj == NULL) {{\n        return -1;\n    }}\n    obj->event = event;\n    return smf_run_state(SMF_CTX(obj));\n}}\n\nconst char *{name}_zephyr_state_name(const {name}_zephyr_t *obj)\n{{\n    if (obj == NULL) {{\n        return \"unknown\";\n    }}\n    const struct smf_state *current = smf_get_current_leaf_state(SMF_CTX((void *)obj));\n{chr(10).join(name_cases)}\n    return \"unknown\";\n}}\n"""


def _generate_zephyr_hooks_template(machine: dict[str, Any]) -> str:
    name = safe_identifier(machine["name"], "sm")
    return f"#include \"{name}_smf.h\"\n\n" + _generate_hooks_template(machine).replace("#include <stdbool.h>\n\n", "")


def _generate_zephyr_main(machine: dict[str, Any]) -> str:
    name = safe_identifier(machine["name"], "sm")
    first_event = machine["events"][0] if machine["events"] else "EVT"
    return f"""#include <zephyr/kernel.h>\n#include <zephyr/logging/log.h>\n\n#include \"{name}_smf.h\"\n\nLOG_MODULE_REGISTER({name}_demo, LOG_LEVEL_INF);\n\nint main(void)\n{{\n    static {name}_zephyr_t machine;\n\n    {name}_zephyr_init(&machine);\n    LOG_INF(\"initial state: %s\", {name}_zephyr_state_name(&machine));\n\n    while (true) {{\n        (void){name}_zephyr_dispatch(&machine, {_zephyr_event_enum(name, first_event)});\n        LOG_INF(\"state: %s\", {name}_zephyr_state_name(&machine));\n        k_sleep(K_MSEC(1000));\n    }}\n\n    return 0;\n}}\n"""


def _generate_zephyr_prj_conf(machine: dict[str, Any]) -> str:
    lines = [
        "CONFIG_SMF=y",
        "CONFIG_LOG=y",
        "CONFIG_MAIN_STACK_SIZE=2048",
    ]
    if _has_hierarchy(machine):
        lines.append("CONFIG_SMF_ANCESTOR_SUPPORT=y")
    if _has_initial_transitions(machine):
        lines.append("CONFIG_SMF_INITIAL_TRANSITION=y")
    return "\n".join(lines) + "\n"


def _generate_zephyr_cmake(machine: dict[str, Any]) -> str:
    name = safe_identifier(machine["name"], "sm")
    project = safe_identifier(f"{name}_zephyr_smf", "app")
    return f"""cmake_minimum_required(VERSION 3.20.0)\nfind_package(Zephyr REQUIRED HINTS $ENV{{ZEPHYR_BASE}})\nproject({project})\n\ntarget_sources(app PRIVATE\n    src/main.c\n    src/{name}_smf.c\n    src/{name}_hooks.c\n)\n"""


def _generate_zephyr_readme(machine: dict[str, Any]) -> str:
    name = safe_identifier(machine["name"], "sm")
    hierarchy = "yes" if _has_hierarchy(machine) else "no"
    initial = "yes" if _has_initial_transitions(machine) else "no"
    return f"""# Zephyr SMF export for {machine['displayName']}\n\nThis folder is a Zephyr-specific State Machine Framework (SMF) starter project.\n\n## Files\n\n- `src/{name}_smf.h` / `src/{name}_smf.c`: generated SMF machine adapter.\n- `src/{name}_hooks.c`: editable hook implementations.\n- `src/main.c`: minimal demo dispatcher.\n- `prj.conf`: enables Zephyr SMF and required hierarchy options.\n\n## Model notes\n\n- Hierarchy detected: {hierarchy}\n- Initial child transition support requested: {initial}\n- Events: {', '.join(machine['events']) or 'none'}\n\nBuild from this folder in a Zephyr workspace, for example:\n\n```sh\nwest build -b <your_board> .\n```\n"""


def _bits_for_count(count: int) -> int:
    return max(1, max(0, count - 1).bit_length())


def _hdl_guard_hooks(machine: dict[str, Any]) -> list[str]:
    return sorted(_guard_hooks(machine))


def _hdl_output_hooks(machine: dict[str, Any]) -> list[str]:
    guard_hooks = set(_hdl_guard_hooks(machine))
    return sorted(hook for hook in machine["hooks"] if hook and hook not in guard_hooks)


def _hdl_transition_records(machine: dict[str, Any]) -> list[dict[str, Any]]:
    records = []
    for transition in _transition_records(machine):
        for source in transition["sources"]:
            item = deepcopy(transition)
            item["source"] = source
            records.append(item)
    return records


def _generate_systemverilog(machine: dict[str, Any]) -> str:
    name = safe_identifier(machine["name"], "sm")
    module = f"{name}_fsm"
    state_bits = _bits_for_count(len(machine["states"]))
    event_bits = _bits_for_count(max(1, len(machine["events"])))
    guard_hooks = _hdl_guard_hooks(machine)
    output_hooks = _hdl_output_hooks(machine)
    state_enum = ",\n".join(f"    SV_STATE_{safe_identifier(state['id'], 'state').upper()} = {state_bits}'d{index}" for index, state in enumerate(machine["states"]))
    event_enum = ",\n".join(f"    SV_EVT_{safe_identifier(event, 'event').upper()} = {event_bits}'d{index}" for index, event in enumerate(machine["events"] or ["EVT"]))
    guard_ports = "\n".join(f"    input  logic guard_{hook}," for hook in guard_hooks)
    output_ports = "\n".join(f"    output logic pulse_{hook}," for hook in output_hooks)
    clear_outputs = "\n".join(f"        pulse_{hook} = 1'b0;" for hook in output_hooks) or "        // no hook pulses"
    cases: list[str] = []
    state_by_id = {s["id"]: s for s in machine["states"]}
    for state in machine["states"]:
        records = [t for t in _hdl_transition_records(machine) if t["source"] == state["id"]]
        if not records:
            continue
        lines = [f"            SV_STATE_{safe_identifier(state['id'], 'state').upper()}: begin"]
        for transition in records:
            cond = f"event == SV_EVT_{safe_identifier(transition['event'], 'event').upper()}"
            if transition.get("guard"):
                cond += f" && guard_{transition['guard']}"
            lines.append(f"                if ({cond}) begin")
            if transition.get("action") in output_hooks:
                lines.append(f"                    pulse_{transition['action']} = 1'b1;")
            if not transition.get("internal"):
                target_state = state_by_id.get(transition["target"], {})
                if state.get("exit") in output_hooks:
                    lines.append(f"                    pulse_{state['exit']} = 1'b1;")
                if target_state.get("entry") in output_hooks:
                    lines.append(f"                    pulse_{target_state['entry']} = 1'b1;")
                lines.append(f"                    next_state = SV_STATE_{safe_identifier(transition['target'], 'state').upper()};")
            lines.append("                end")
        lines.append("            end")
        cases.append("\n".join(lines))
    initial = f"SV_STATE_{safe_identifier(machine['initial'], 'state').upper()}"
    joined_cases = "\n".join(cases) if cases else "            default: begin end"
    return f"""// Auto-generated SystemVerilog FSM from Pin Configurator CHSM.\n// Hierarchical transitions are flattened for synthesis.\n\npackage {module}_pkg;\n  typedef enum logic [{state_bits - 1}:0] {{\n{state_enum}\n  }} state_t;\n\n  typedef enum logic [{event_bits - 1}:0] {{\n{event_enum}\n  }} event_t;\nendpackage\n\nmodule {module} import {module}_pkg::*; (\n    input  logic clk,\n    input  logic rst_n,\n    input  logic event_valid,\n    input  event_t event,\n{guard_ports + chr(10) if guard_ports else ''}{output_ports + chr(10) if output_ports else ''}    output state_t state\n);\n\n    state_t next_state;\n\n    always_comb begin\n        next_state = state;\n{clear_outputs}\n        if (event_valid) begin\n            unique case (state)\n{joined_cases}\n            default: begin end\n            endcase\n        end\n    end\n\n    always_ff @(posedge clk or negedge rst_n) begin\n        if (!rst_n) begin\n            state <= {initial};\n        end else begin\n            state <= next_state;\n        end\n    end\n\nendmodule\n"""


def _generate_verilog(machine: dict[str, Any]) -> str:
    name = safe_identifier(machine["name"], "sm")
    module = f"{name}_fsm"
    state_bits = _bits_for_count(len(machine["states"]))
    event_bits = _bits_for_count(max(1, len(machine["events"])))
    guard_hooks = _hdl_guard_hooks(machine)
    output_hooks = _hdl_output_hooks(machine)
    extra_ports = []
    extra_ports.extend(f"    input wire guard_{hook}" for hook in guard_hooks)
    extra_ports.extend(f"    output reg pulse_{hook}" for hook in output_hooks)
    port_lines = [
        "    input wire clk",
        "    input wire rst_n",
        "    input wire event_valid",
        f"    input wire [{event_bits - 1}:0] event",
        f"    output reg [{state_bits - 1}:0] state",
    ] + extra_ports
    state_params = "\n".join(f"localparam [{state_bits - 1}:0] V_STATE_{safe_identifier(state['id'], 'state').upper()} = {state_bits}'d{index};" for index, state in enumerate(machine["states"]))
    event_params = "\n".join(f"localparam [{event_bits - 1}:0] V_EVT_{safe_identifier(event, 'event').upper()} = {event_bits}'d{index};" for index, event in enumerate(machine["events"] or ["EVT"]))
    clear_outputs = "\n".join(f"        pulse_{hook} = 1'b0;" for hook in output_hooks) or "        // no hook pulses"
    cases: list[str] = []
    state_by_id = {s["id"]: s for s in machine["states"]}
    for state in machine["states"]:
        records = [t for t in _hdl_transition_records(machine) if t["source"] == state["id"]]
        if not records:
            continue
        lines = [f"            V_STATE_{safe_identifier(state['id'], 'state').upper()}: begin"]
        for transition in records:
            cond = f"event == V_EVT_{safe_identifier(transition['event'], 'event').upper()}"
            if transition.get("guard"):
                cond += f" && guard_{transition['guard']}"
            lines.append(f"                if ({cond}) begin")
            if transition.get("action") in output_hooks:
                lines.append(f"                    pulse_{transition['action']} = 1'b1;")
            if not transition.get("internal"):
                target_state = state_by_id.get(transition["target"], {})
                if state.get("exit") in output_hooks:
                    lines.append(f"                    pulse_{state['exit']} = 1'b1;")
                if target_state.get("entry") in output_hooks:
                    lines.append(f"                    pulse_{target_state['entry']} = 1'b1;")
                lines.append(f"                    next_state = V_STATE_{safe_identifier(transition['target'], 'state').upper()};")
            lines.append("                end")
        lines.append("            end")
        cases.append("\n".join(lines))
    initial = f"V_STATE_{safe_identifier(machine['initial'], 'state').upper()}"
    joined_port_lines = ",\n".join(port_lines)
    joined_cases = "\n".join(cases) if cases else "            default: begin end"
    return f"""// Auto-generated Verilog-2001 FSM from Pin Configurator CHSM.\n// Hierarchical transitions are flattened for synthesis.\n\nmodule {module}(\n{joined_port_lines}\n);\n\n{state_params}\n{event_params}\n\nreg [{state_bits - 1}:0] next_state;\n\nalways @* begin\n    next_state = state;\n{clear_outputs}\n    if (event_valid) begin\n        case (state)\n{joined_cases}\n            default: begin end\n        endcase\n    end\nend\n\nalways @(posedge clk or negedge rst_n) begin\n    if (!rst_n) begin\n        state <= {initial};\n    end else begin\n        state <= next_state;\n    end\nend\n\nendmodule\n"""


def _vhdl_bits(value: int, width: int) -> str:
    return format(value, f"0{width}b")


def _generate_vhdl(machine: dict[str, Any]) -> str:
    name = safe_identifier(machine["name"], "sm")
    entity = f"{name}_fsm"
    state_bits = _bits_for_count(len(machine["states"]))
    event_bits = _bits_for_count(max(1, len(machine["events"])))
    guard_hooks = _hdl_guard_hooks(machine)
    output_hooks = _hdl_output_hooks(machine)
    extra_ports = []
    extra_ports.extend(f"        guard_{hook} : in std_logic" for hook in guard_hooks)
    extra_ports.extend(f"        pulse_{hook} : out std_logic" for hook in output_hooks)
    port_lines = [
        "        clk : in std_logic",
        "        rst_n : in std_logic",
        "        event_valid : in std_logic",
        f"        event : in std_logic_vector({event_bits - 1} downto 0)",
        f"        state_out : out std_logic_vector({state_bits - 1} downto 0)",
    ] + extra_ports
    constants = []
    for index, state in enumerate(machine["states"]):
        constants.append(f"    constant VHDL_STATE_{safe_identifier(state['id'], 'state').upper()} : std_logic_vector({state_bits - 1} downto 0) := \"{_vhdl_bits(index, state_bits)}\";")
    for index, event in enumerate(machine["events"] or ["EVT"]):
        constants.append(f"    constant VHDL_EVT_{safe_identifier(event, 'event').upper()} : std_logic_vector({event_bits - 1} downto 0) := \"{_vhdl_bits(index, event_bits)}\";")
    clear_outputs = "\n".join(f"        pulse_{hook} <= '0';" for hook in output_hooks) or "        -- no hook pulses"
    cases: list[str] = []
    state_by_id = {s["id"]: s for s in machine["states"]}
    for state in machine["states"]:
        records = [t for t in _hdl_transition_records(machine) if t["source"] == state["id"]]
        if not records:
            continue
        lines = [f"            when VHDL_STATE_{safe_identifier(state['id'], 'state').upper()} =>"]
        for transition in records:
            cond = f"event = VHDL_EVT_{safe_identifier(transition['event'], 'event').upper()}"
            if transition.get("guard"):
                cond += f" and guard_{transition['guard']} = '1'"
            lines.append(f"                if {cond} then")
            if transition.get("action") in output_hooks:
                lines.append(f"                    pulse_{transition['action']} <= '1';")
            if not transition.get("internal"):
                target_state = state_by_id.get(transition["target"], {})
                if state.get("exit") in output_hooks:
                    lines.append(f"                    pulse_{state['exit']} <= '1';")
                if target_state.get("entry") in output_hooks:
                    lines.append(f"                    pulse_{target_state['entry']} <= '1';")
                lines.append(f"                    next_state <= VHDL_STATE_{safe_identifier(transition['target'], 'state').upper()};")
            lines.append("                end if;")
        cases.append("\n".join(lines))
    initial = f"VHDL_STATE_{safe_identifier(machine['initial'], 'state').upper()}"
    joined_port_lines = ";\n".join(port_lines)
    joined_constants = "\n".join(constants)
    joined_cases = "\n".join(cases) if cases else "            when others => null;"
    return f"""-- Auto-generated VHDL FSM from Pin Configurator CHSM.\n-- Hierarchical transitions are flattened for synthesis.\n\nlibrary ieee;\nuse ieee.std_logic_1164.all;\nuse ieee.numeric_std.all;\n\nentity {entity} is\n    port (\n{joined_port_lines}\n    );\nend entity;\n\narchitecture rtl of {entity} is\n{joined_constants}\n    signal state_reg : std_logic_vector({state_bits - 1} downto 0) := {initial};\n    signal next_state : std_logic_vector({state_bits - 1} downto 0);\nbegin\n    state_out <= state_reg;\n\n    process(all)\n    begin\n        next_state <= state_reg;\n{clear_outputs}\n        if event_valid = '1' then\n            case state_reg is\n{joined_cases}\n            when others => null;\n            end case;\n        end if;\n    end process;\n\n    process(clk, rst_n)\n    begin\n        if rst_n = '0' then\n            state_reg <= {initial};\n        elsif rising_edge(clk) then\n            state_reg <= next_state;\n        end if;\n    end process;\nend architecture;\n"""


def _generate_hdl_readme(machine: dict[str, Any]) -> str:
    guard_hooks = _hdl_guard_hooks(machine)
    output_hooks = _hdl_output_hooks(machine)
    return f"""# HDL state-machine export\n\nThis bundle contains flattened synthesizable HDL views of `{machine['name']}`.\n\n- `systemverilog/{machine['name']}_fsm.sv`: SystemVerilog package + FSM module.\n- `verilog/{machine['name']}_fsm.v`: Verilog-2001 FSM module.\n- `vhdl/{machine['name']}_fsm.vhd`: VHDL FSM entity/architecture.\n\n## Mapping\n\n- CHSM states become encoded FSM states.\n- CHSM events become encoded `event` values sampled when `event_valid` is high.\n- Guard hooks become input pins: {', '.join('guard_' + h for h in guard_hooks) or 'none'}.\n- Entry, exit, do, and action hooks become one-cycle pulse outputs: {', '.join('pulse_' + h for h in output_hooks) or 'none'}.\n- Composite-state transitions are expanded to descendant states for synthesizable HDL.\n\nReview the generated comments before connecting the HDL to safety-critical logic.\n"""


def _generate_plantuml(machine: dict[str, Any]) -> str:
    lines = ["@startuml", f"title {machine['displayName']}", f"[*] --> {machine['initial']}"]
    for state in machine["states"]:
        if state.get("parent"):
            continue
        children = [s for s in machine["states"] if s.get("parent") == state["id"]]
        if children:
            lines.append(f"state {state['id']} {{")
            for child in children:
                lines.append(f"  state {child['id']} as \"{child['name']}\"")
            lines.append("}")
        else:
            lines.append(f"state {state['id']} as \"{state['name']}\"")
    for t in machine["transitions"]:
        label = t["event"]
        if t.get("guard"):
            label += f" [{t['guard']}]"
        if t.get("action"):
            label += f" / {t['action']}"
        lines.append(f"{t['source']} --> {t['target']} : {label}")
    lines.append("@enduml")
    return "\n".join(lines) + "\n"


def _generate_mermaid(machine: dict[str, Any]) -> str:
    lines = ["stateDiagram-v2", f"    [*] --> {machine['initial']}"]
    for t in machine["transitions"]:
        label = t["event"]
        if t.get("guard"):
            label += f" [{t['guard']}]"
        if t.get("action"):
            label += f" / {t['action']}"
        lines.append(f"    {t['source']} --> {t['target']}: {label}")
    return "\n".join(lines) + "\n"


def _generate_dot(machine: dict[str, Any]) -> str:
    lines = [f"digraph {safe_identifier(machine['name'], 'sm')} {{", "  rankdir=LR;", "  node [shape=rounded];"]
    lines.append(f"  __start [shape=point];")
    lines.append(f"  __start -> {machine['initial']};")
    for state in machine["states"]:
        lines.append(f"  {state['id']} [label=\"{state['name']}\"];")
    for t in machine["transitions"]:
        label = t["event"]
        if t.get("guard"):
            label += f" [{t['guard']}]"
        lines.append(f"  {t['source']} -> {t['target']} [label=\"{label}\"];")
    lines.append("}")
    return "\n".join(lines) + "\n"


def generate_artifacts(machine: dict[str, Any]) -> dict[str, Any]:
    """Generate a complete CHSM export bundle."""
    model = normalize_machine(machine)
    model_name = safe_identifier(model["name"], "sm")
    findings = validate_machine(model)
    artifacts = {
        "chsm/model.chsm.json": json.dumps(model, indent=2, sort_keys=True) + "\n",
        f"chsm/{model_name}.h": _generate_c_header(model),
        f"chsm/{model_name}.c": _generate_c_source(model),
        f"chsm/{model_name}_hooks.template.c": _generate_hooks_template(model),
        f"chsm/{model_name}.py": _generate_python(model),
        f"chsm/{model_name}.js": _generate_js(model),
        f"chsm/{safe_identifier(model['name'], 'StateMachine')}.java": _generate_java(model),
        f"chsm/{model_name}.ino": _generate_arduino(model),
        f"chsm/zephyr/src/{model_name}_smf.h": _generate_zephyr_smf_header(model),
        f"chsm/zephyr/src/{model_name}_smf.c": _generate_zephyr_smf_source(model),
        f"chsm/zephyr/src/{model_name}_hooks.c": _generate_zephyr_hooks_template(model),
        "chsm/zephyr/src/main.c": _generate_zephyr_main(model),
        "chsm/zephyr/prj.conf": _generate_zephyr_prj_conf(model),
        "chsm/zephyr/CMakeLists.txt": _generate_zephyr_cmake(model),
        "chsm/zephyr/README.md": _generate_zephyr_readme(model),
        f"chsm/hdl/systemverilog/{model_name}_fsm.sv": _generate_systemverilog(model),
        f"chsm/hdl/verilog/{model_name}_fsm.v": _generate_verilog(model),
        f"chsm/hdl/vhdl/{model_name}_fsm.vhd": _generate_vhdl(model),
        "chsm/hdl/README.md": _generate_hdl_readme(model),
        "chsm/state_machine.puml": _generate_plantuml(model),
        "chsm/state_machine.mmd": _generate_mermaid(model),
        "chsm/state_machine.dot": _generate_dot(model),
        "chsm/validation_report.md": _generate_validation_report(model, findings),
        "chsm/README.md": _generate_readme(model),
    }
    return {"model": model, "findings": findings, "artifacts": artifacts}


def _generate_validation_report(machine: dict[str, Any], findings: list[dict[str, str]]) -> str:
    rows = ["# CHSM Validation Report", "", f"Machine: `{machine['name']}`", ""]
    if not findings:
        rows.append("No validation findings.")
    else:
        rows.extend(["| Severity | Code | Target | Message |", "|---|---|---|---|"])
        for finding in findings:
            rows.append(f"| {finding['severity']} | {finding['code']} | `{finding['target']}` | {finding['message']} |")
    rows.extend(["", "## Coverage", "", f"- States: {len(machine['states'])}", f"- Transitions: {len(machine['transitions'])}", f"- Events: {len(machine['events'])}", f"- Hooks: {len(machine['hooks'])}", ""])
    return "\n".join(rows)


def _generate_readme(machine: dict[str, Any]) -> str:
    return f"""# {machine['displayName']} CHSM export\n\nThis folder was generated by the Pin Configurator State Machine / CHSM editor.\n\nThe bundle contains:\n\n- C99 header/source with a run-to-completion dispatch function.\n- Hook template for entry, exit, guard, and action functions.\n- Arduino sketch starter.\n- Python, JavaScript, and Java reference implementations.\n- PlantUML, Mermaid, and Graphviz documentation outputs.\n- `model.chsm.json`, the canonical editable model.\n\nThe C output is intentionally small and deterministic so it can be used from\nZephyr, bare-metal firmware, Arduino, or PlatformIO projects.\n"""
