"""
CLVForge CLI entry point.

Combines the pipeline runner commands under the top-level `clvforge` command.
"""

from __future__ import annotations

import sys

import typer

from clvforge.pipeline.runner import app as pipeline_app

app = typer.Typer(
    name="clvforge",
    help="CLVForge – Cohort Customer Lifetime Value Engine",
    add_completion=False,
)

app.add_typer(pipeline_app, name="pipeline")


@app.command()
def version() -> None:
    """Print the CLVForge version."""
    from clvforge import __version__
    typer.echo(f"CLVForge v{__version__}")


@app.command()
def serve(
    host: str = typer.Option("127.0.0.1", "--host"),
    port: int = typer.Option(8000, "--port"),
    reload: bool = typer.Option(False, "--reload"),
    workers: int = typer.Option(1, "--workers"),
) -> None:
    """Start the FastAPI server."""
    import uvicorn
    uvicorn.run(
        "clvforge.api.main:app",
        host=host,
        port=port,
        reload=reload,
        access_log=False,
        loop="asyncio:SelectorEventLoop" if sys.platform == "win32" else "auto",
        workers=workers if not reload else 1,
    )


if __name__ == "__main__":
    app()
