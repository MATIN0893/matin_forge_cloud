"""Execute shell commands for the /command endpoint."""

import asyncio
import shlex


async def execute_command(command: str) -> str:
    """Run a command in a subprocess with a 30 second timeout and return its output."""
    try:
        args = shlex.split(command)
    except ValueError as e:
        return f"Invalid command: {e}"

    if not args:
        return "Empty command"

    try:
        proc = await asyncio.create_subprocess_exec(
            *args,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        try:
            stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=30)
        except asyncio.TimeoutError:
            proc.kill()
            await proc.wait()
            return "Command timed out"
        if proc.returncode != 0:
            return f"Error ({proc.returncode}): {stderr.decode(errors='replace').strip()}"
        return stdout.decode(errors="replace").strip()
    except FileNotFoundError:
        return "Command not found"
    except Exception as e:
        return f"Execution failed: {e}"
