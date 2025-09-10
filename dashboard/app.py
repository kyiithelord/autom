from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from jinja2 import Environment, FileSystemLoader
import os

app = FastAPI(title=os.getenv("DASHBOARD_TITLE", "Simple Odoo.sh-like UI"))

# Mount static files
app.mount("/static", StaticFiles(directory="static"), name="static")

# Setup Jinja2 templates
templates = Environment(loader=FileSystemLoader("templates"))


def get_context():
    return {
        "title": os.getenv("DASHBOARD_TITLE", "Simple Odoo.sh-like UI"),
        "odoo_url": os.getenv("ODOO_URL", "http://localhost:8069"),
        "code_url": os.getenv("CODE_URL", "http://localhost:8443"),
        "shell_url": os.getenv("SHELL_URL", "http://localhost:7681"),
        "mailhog_url": os.getenv("MAILHOG_URL", "http://localhost:8025"),
    }

@app.get("/", response_class=HTMLResponse)
async def index(_: Request):
    context = get_context()
    context["current_tab"] = "history"
    template = templates.get_template("history.html")
    return template.render(**context)

@app.get("/mails", response_class=HTMLResponse)
async def mails(_: Request):
    context = get_context()
    context["current_tab"] = "mails"
    template = templates.get_template("mails.html")
    return template.render(**context)

@app.get("/shell", response_class=HTMLResponse)
async def shell(_: Request):
    context = get_context()
    context["current_tab"] = "shell"
    template = templates.get_template("shell.html")
    return template.render(**context)

@app.get("/editor", response_class=HTMLResponse)
async def editor(_: Request):
    context = get_context()
    context["current_tab"] = "editor"
    template = templates.get_template("editor.html")
    return template.render(**context)

@app.get("/monitor", response_class=HTMLResponse)
async def monitor(_: Request):
    context = get_context()
    context["current_tab"] = "monitor"
    template = templates.get_template("monitor.html")
    return template.render(**context)

@app.get("/logs", response_class=HTMLResponse)
async def logs(_: Request):
    context = get_context()
    context["current_tab"] = "logs"
    template = templates.get_template("logs.html")
    return template.render(**context)

@app.get("/upgrade", response_class=HTMLResponse)
async def upgrade(_: Request):
    context = get_context()
    context["current_tab"] = "upgrade"
    template = templates.get_template("upgrade.html")
    return template.render(**context)

@app.get("/settings", response_class=HTMLResponse)
async def settings(_: Request):
    context = get_context()
    context["current_tab"] = "settings"
    template = templates.get_template("settings.html")
    return template.render(**context)

@app.get("/healthz")
async def healthz():
    return {"status": "ok"}


