"""Sierra CLI — discover business workflows in source code."""

from __future__ import annotations

import sys

import click

from . import __version__


@click.command()
@click.argument("repo_path", type=click.Path(exists=True))
@click.option("--focus", type=str, default=None, help="Subdirectory to focus analysis on")
@click.option("--output", "-o", type=str, default="./sierra-output", help="Output directory")
@click.option("--generate", is_flag=True, help="Generate agent code after discovery")
@click.option(
    "--framework",
    type=click.Choice(["claude", "openai", "langgraph"]),
    default="claude",
    help="Agent framework for code generation",
)
@click.option("--model", type=str, default="claude-sonnet-4-20250514", help="Claude model to use")
@click.option("--app-url", type=str, default=None, help="Running app URL for real integration (e.g. http://localhost:3000)")
@click.version_option(version=__version__)
def main(
    repo_path: str,
    focus: str | None,
    output: str,
    generate: bool,
    framework: str,
    model: str,
    app_url: str | None,
) -> None:
    """Discover business workflows in a source code repository."""
    from .discovery import AuthError, ContextTooLongError, DiscoveryError, discover_workflows
    from .formatter import format_discovery_output, write_output
    from .validator import summarize_validation, validate_citations
    from .walker import EmptyRepoError, enumerate_files, select_files

    click.echo(f"Sierra v{__version__} — scanning {repo_path}")
    click.echo()

    # Step 1: Walk the repo
    try:
        click.echo("Step 1/3: Scanning files...")
        all_files = enumerate_files(repo_path, focus=focus)
        selected, was_truncated = select_files(all_files)

        total_files = len(all_files)
        selected_count = len(selected)
        total_tokens = sum(f.token_count for f in selected)

        if was_truncated:
            click.echo(
                f"  Large repo ({total_files} files). "
                f"Analyzing top {selected_count} files ({total_tokens:,} tokens). "
                f"Use --focus to narrow scope."
            )
        else:
            click.echo(f"  Found {selected_count} source files ({total_tokens:,} tokens)")

    except EmptyRepoError as e:
        click.echo(f"Error: {e}", err=True)
        sys.exit(1)
    except FileNotFoundError as e:
        click.echo(f"Error: {e}", err=True)
        sys.exit(1)

    # Step 2: Discover workflows
    try:
        click.echo("Step 2/3: Discovering workflows...")
        result = discover_workflows(selected, model=model)
        click.echo(f"  Found {len(result.workflows)} workflow(s)")
    except AuthError as e:
        click.echo(f"Error: {e}", err=True)
        sys.exit(1)
    except ContextTooLongError as e:
        click.echo(f"Error: {e}", err=True)
        sys.exit(1)
    except DiscoveryError as e:
        click.echo(f"Error: {e}", err=True)
        sys.exit(1)

    # Step 3: Validate and format
    click.echo("Step 3/3: Validating citations & formatting output...")
    validation_results = validate_citations(result.workflows, repo_path)
    validation_summary = summarize_validation(validation_results)

    for wf_name, counts in validation_summary.items():
        v, p, u = counts["verified"], counts["partially_verified"], counts["unverified"]
        click.echo(f"  {wf_name}: {v} verified, {p} partial, {u} unverified")

    # Write output
    content = format_discovery_output(result, validation_results)
    output_file = write_output(content, output)
    click.echo()
    click.echo(f"Workflow map written to: {output_file}")

    # Print summary
    if result.workflows:
        click.echo()
        click.echo("Discovered workflows:")
        for i, wf in enumerate(
            sorted(result.workflows, key=lambda w: -w.confidence), 1
        ):
            confidence_pct = f"{wf.confidence * 100:.0f}%"
            click.echo(f"  {i}. {wf.name} ({confidence_pct} confidence)")
            click.echo(f"     Entry: {wf.entry_point.file}:{wf.entry_point.line}")
            click.echo(f"     Steps: {len(wf.steps)}")

    # Optional: Generate agent code
    if generate and result.workflows:
        _run_generation(result, selected, framework, model, output, app_url)


def _run_generation(result, files, framework, model, output_dir, app_url=None):
    """Run agent code generation for discovered workflows."""
    from .generator import generate_agent, write_agent_output

    click.echo()
    mode = "live integration" if app_url else "standalone mock"
    click.echo(f"Generating agent code (framework: {framework}, mode: {mode})...")
    if app_url:
        click.echo(f"  App URL: {app_url}")

    for i, wf in enumerate(result.workflows, 1):
        click.echo(f"  Generating agent for: {wf.name}...")
        try:
            agent_files = generate_agent(
                wf, files, framework=framework, model=model, app_url=app_url,
            )
            out_path = write_agent_output(agent_files, wf.name, output_dir)
            click.echo(f"  Written to: {out_path}")
        except Exception as e:
            click.echo(f"  Error generating agent for {wf.name}: {e}", err=True)
            continue

    click.echo()
    click.echo("Done!")


if __name__ == "__main__":
    main()
