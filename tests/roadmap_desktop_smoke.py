"""Run the visual workspace through Toodle's real Windows WebView2 host."""
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from time import monotonic, sleep
from unittest.mock import patch

from cyber_mission.desktop import run


def verify(window, api, folder):
    def evaluate(source):
        return window.evaluate_js(source)

    def wait(expression):
        deadline = monotonic() + 22
        while monotonic() < deadline:
            if window.events.loaded.is_set() and evaluate(expression):
                return
            sleep(.13)
        details = evaluate("document.querySelector('dialog[open]')?.innerText || document.body.innerText.slice(0,1600)")
        raise AssertionError(f"{expression}\n{details}")

    def click(selector):
        literal = json.dumps(selector)
        wait(f"Boolean(document.querySelector({literal}))")
        evaluate(f"document.querySelector({literal}).click()")

    def text_button(label):
        find = f"[...document.querySelectorAll('dialog[open] button')].find(e=>e.textContent.trim()==={json.dumps(label)})"
        wait(f"Boolean({find} && !({find}).disabled)")
        evaluate(f"({find}).click()")

    def choose(selector, value):
        evaluate(f"""(()=>{{
            const input=document.querySelector({json.dumps(selector)});
            Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype,'value').set.call(input,{json.dumps(value)});
            input.dispatchEvent(new Event('change',{{bubbles:true}}));
        }})()""")

    def bridge(operation, **values):
        reply = api.call(operation, values)
        assert "data" in reply, reply
        return reply["data"]

    def field(selector, value):
        evaluate(f"""(()=>{{
            const input=document.querySelector({json.dumps(selector)});
            const prototype=input instanceof HTMLTextAreaElement?HTMLTextAreaElement.prototype:HTMLInputElement.prototype;
            Object.getOwnPropertyDescriptor(prototype,'value').set.call(input,{json.dumps(value)});
            input.dispatchEvent(new Event('input',{{bubbles:true}}));
        }})()""")

    def drag(selector, x, y):
        # Synthetic pointer gestures exercise the canvas without moving the system mouse.
        evaluate(f"""(()=>{{
            const target=document.querySelector({json.dumps(selector)});
            const layer=document.querySelector('.rm-canvas');
            const original=layer.setPointerCapture;
            layer.setPointerCapture=()=>{{}};
            const box=target.getBoundingClientRect();
            const left=box.left+box.width/2,top=box.top+box.height/2;
            const dispatch=(target,type,clientX,clientY)=>target.dispatchEvent(new PointerEvent(type,
                {{bubbles:true,pointerId:52,button:0,buttons:type==='pointerup'?0:1,clientX,clientY}}));
            dispatch(target,'pointerdown',left,top);
            dispatch(layer,'pointermove',left+{x},top+{y});
            dispatch(layer,'pointerup',left+{x},top+{y});
            layer.setPointerCapture=original;
        }})()""")

    wait("Boolean(document.querySelector('button[aria-label=Roadmaps]'))")
    start = bridge("workspace")
    project = bridge("save_project", values={"title": "Field research", "status": "In Progress"})
    view = bridge("roadmap_command", action="create", values={"project_id": project, "title": "Research board"})
    phase = bridge("roadmap", phase=True, values={"title": "Planning", "project_id": project})
    task = bridge("save_task", values={"title": "Collect sources", "phase_id": phase, "due_date": start["today"]})
    leaf = bridge("save_task", values={"title": "Read field notes", "phase_id": phase, "parent_id": task})
    click('button[aria-label="Refresh dashboard"]')
    wait("document.querySelector('.toast')?.textContent.includes('Dashboard refreshed')")
    click('button[aria-label="Roadmaps"]')
    wait("document.querySelector('.rm-canvas-title')?.textContent.includes('Field research')")
    wait("document.querySelectorAll('.rm-card').length===2")
    click('button[aria-label="Expand Planning"]')
    wait("[...document.querySelectorAll('.rm-card-name')].some(e=>e.textContent==='Collect sources')")
    click('button[aria-label="Expand Collect sources"]')
    click('button[aria-label="Fit roadmap to screen"]')
    wait("document.querySelector('button[aria-label=\"Complete Read field notes\"]')!==null")
    click('button[aria-label="Complete Read field notes"]')
    wait("document.querySelector('.rm-canvas-bottom')?.textContent.includes('1/1 tasks complete')")
    assert next(n for n in bridge("roadmap_graph", identifier=view)["nodes"] if n["id"] == f"t{leaf}")["record"]["status"] == "Completed"
    click('button[aria-label="Undo (Ctrl+Z)"]')
    wait("document.querySelector('.rm-canvas-bottom')?.textContent.includes('0/1 tasks complete')")
    click('button[aria-label="Redo (Ctrl+Shift+Z)"]')
    wait("document.querySelector('.rm-canvas-bottom')?.textContent.includes('1/1 tasks complete')")
    click('button[aria-label="Fit roadmap to screen"]')
    wait("document.querySelectorAll('.rm-card').length===4")
    drag('.rm-card[data-type=phase] .rm-card-top', 35, 15)
    wait("document.querySelector('.rm-save-state')?.textContent.includes('All changes saved')")
    graph = bridge("roadmap_graph", identifier=view)
    assert f"p{phase}" in graph["state"]["positions"]["tree"], graph["state"]
    drag('.rm-card[data-type=phase] .rm-size-handle', 33, 15)
    wait("document.querySelector('.rm-save-state')?.textContent.includes('All changes saved')")
    graph = bridge("roadmap_graph", identifier=view)
    assert graph["state"]["styles"][f"p{phase}"]["width"] > 235
    for layout in ("horizontal", "mind", "flow", "tree"):
        choose('select[aria-label="Layout"]', layout)
        click('button[aria-label="Fit roadmap to screen"]')
        wait("document.querySelector('.rm-map-view')!==null")
    before_panning = evaluate("document.querySelector('.rm-plane').style.transform")
    evaluate("document.querySelector('.rm-map').dispatchEvent(new KeyboardEvent('keydown',{key:'ArrowRight',bubbles:true}))")
    wait(f"document.querySelector('.rm-plane').style.transform !== {json.dumps(before_panning)}")
    click('button[aria-label="Fit roadmap to screen"]')
    click('button[aria-label="Focus on selected branch"]')
    wait("[...document.querySelectorAll('.rm-crumbs button')].some(e=>e.textContent.includes('Exit focus'))")
    evaluate("[...document.querySelectorAll('.rm-crumbs button')].find(e=>e.textContent.includes('Exit focus')).click()")
    click('button[aria-label="Show outline"]')
    wait("Boolean(document.querySelector('.rm-outline'))")
    click('button[aria-label="Close outline"]')
    click('button[aria-label="Use light theme"]')
    wait("document.querySelector('.app')?.dataset.theme==='light'")
    click('button[aria-label="Use dark theme"]')

    def file_dialog(_kind, **options):
        return (str(folder / options["save_filename"]),)

    signatures = {"png": b"\x89PNG", "svg": b"<svg", "pdf": b"%PDF", "json": b"{", "md": b"# "}
    with patch.object(window, "create_file_dialog", file_dialog):
        for extension, signature in signatures.items():
            click('button[aria-label="Export roadmap"]')
            wait("Boolean(document.querySelector('dialog[open] select'))")
            choose('dialog[open] select', extension)
            text_button("Save export")
            wait("!document.querySelector('dialog[open]')")
            assert (folder / f"toodle-roadmap.{extension}").read_bytes().startswith(signature), extension
    evaluate("[...document.querySelectorAll('.rm-workspace-actions button')].find(e=>e.textContent.trim()==='Import').click()")
    wait("Boolean(document.querySelector('dialog[open] textarea'))")
    field("dialog[open] textarea", "# Draft roadmap\n## Draft phase\n- Draft task")
    text_button("Preview text")
    wait("document.querySelector('.rm-import-summary')?.textContent.includes('Draft roadmap')")
    text_button("Cancel")
    assert len(bridge("workspace")["roadmaps"]) == 1
    click('button[aria-label="Projects"]')
    wait("document.querySelector('h1')?.textContent==='Projects'")
    click('button[aria-label="Roadmaps"]')
    wait("document.querySelector('.rm-canvas-title')?.textContent.includes('Field research')")
    state = bridge("roadmap_graph", identifier=view)["state"]
    assert state["preferences"]["layout"] == "tree" and f"p{phase}" in state["styles"]
    assert evaluate("performance.getEntriesByType('resource').every(e=>new URL(e.name).origin===location.origin || e.name.startsWith('data:'))")
    print("WebView2 roadmap smoke passed: linked views, expansion, completion, undo/redo, drag, resize, layouts, minimap, focus, outline, themes, five exports, import cancellation, and local resources.", flush=True)


if __name__ == "__main__":
    failures = []
    with TemporaryDirectory(prefix="toodle-roadmap-smoke-") as temp:
        folder = Path(temp)
        os.environ["TOODLE_DATA_DIR"] = str(folder / "workspace")

        def test(window, api):
            try:
                verify(window, api, folder)
            except BaseException as exception:
                failures.append(exception)
            finally:
                window.destroy()

        run(lambda window, api: Thread(target=test, args=(window, api), daemon=True).start())
    if failures:
        raise failures[0]
