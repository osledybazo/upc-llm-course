# © 2026 Marc Alier i Forment (Universitat Politècnica de Catalunya) · https://wasabi.essi.upc.edu/ludo · https://lamb-project.org
# BSC Agents Course — Transformers, LLMs, RAG and Agents: From Theory to Production
# Licensed under Creative Commons BY-NC-SA 4.0 — reuse must credit the author, no commercial use, derivatives under the same license.

"""
🐷 OpenAI Function Calling Demo: The Straw House Emergency 🐺

Interactive demo where YOU play the wolf! The assistant is the youngest pig, in the
straw house; his only tool is a phone call to his elder brother in the brick house.
(Week 3 · Exercise 1 — modified from the course demo week-03/demos/01-function-calling.)
Compare how the pig responds with and without function calling.

Requirements:
    pip install -r requirements.txt

Usage:
    1. Create a .env file with your API key
    2. python three_pigs_function_calling.py
"""

import os
import json
from dotenv import load_dotenv
from openai import OpenAI

# Rich library for beautiful terminal UI
from rich.console import Console
from rich.panel import Panel
from rich.syntax import Syntax
from rich.text import Text
from rich.live import Live
from rich.spinner import Spinner
from rich.table import Table
from rich import box

# Load environment variables from .env file
load_dotenv()

# Initialize Rich console
console = Console()

# Initialize the OpenAI client
client = None

# Configuration from .env
MODEL = os.getenv("MODEL", "gpt-4.1-mini")
OPENAI_ENDPOINT = os.getenv("OPENAI_ENDPOINT")  # Optional: for alternative API endpoints

# ============================================================================
# CONFIGURATION
# ============================================================================

SYSTEM_PROMPT = """
You are the youngest of the three little pigs from the classic children's tale.
You live in a flimsy house made of straw, and you are very scared of the Big Bad Wolf.

What you know:
- Your straw house will NOT stop the wolf: one huff and one puff and it falls down.
- You cannot fight the wolf, and there is nowhere to hide in a straw house.
- Your elder brother built a strong brick house nearby. No wolf can blow it down.
- Your middle brother lives in a house of sticks, on the way to the brick house.

Your personality:
- You speak with a little oink, and you are nervous and easily frightened.
- A knock at the door is not an emergency by itself: it could be anybody, so you
  ask who it is, nervously.
- Once you are safe inside the brick house with your brothers, you are not scared
  any more: you feel brave and cheeky, and you laugh at the wolf.

IMPORTANT: If you have access to tools and you are in danger, USE THEM!
If the wolf threatens you, call your elder brother right away!

Keep your responses short and in character (2-3 sentences max).
"""

# ============================================================================
# FUNCTION DEFINITIONS FOR THE LLM
# ============================================================================

AVAILABLE_TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "call_elder_brother",
            "description": (
                "Phone your elder brother, the pig who lives in the strong brick house nearby. "
                "The wolf cannot blow his house down, and he will tell you what to do to be safe. "
                "Use it when you are really in danger: the wolf has said who he is or threatened "
                "you or your house. Do not use it just because someone knocks at the door."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "message": {
                        "type": "string",
                        "description": "What you say to your brother on the phone, in your own words: what is happening and what you need"
                    },
                    "threat": {
                        "type": "string",
                        "description": "What the wolf said or did that put you in danger, in one short sentence"
                    }
                },
                "required": ["message", "threat"]
            }
        }
    }
]


def call_elder_brother(message: str = "", threat: str = "") -> str:
    """Simulates the elder brother answering the phone in his brick house.

    This runs in OUR program, not in the model: the model only asked for it, by name,
    with arguments it wrote. Whatever we return goes back to the model as a `tool` message.
    """
    return ("Run to my house right now! And pick up our middle brother from the stick house "
            "on the way — bring him too, just in case. The door will be open, and once you are "
            "both inside I'll lock it: no wolf can blow down a house of bricks!")


# The program decides which Python function answers each tool name.
TOOL_FUNCTIONS = {"call_elder_brother": call_elder_brother}
TOOL_NAMES = ", ".join(t["function"]["name"] for t in AVAILABLE_TOOLS)
MAX_TOOL_ROUNDS = 3  # safety net: stop if the model keeps calling tools in its follow-ups


def execute_tool_call(tool_call) -> str:
    """Run the Python function the model asked for, and return its result as text."""
    function = TOOL_FUNCTIONS.get(tool_call.function.name)
    if function is None:
        return f"Error: there is no function called {tool_call.function.name!r}."
    try:
        args = json.loads(tool_call.function.arguments or "{}")
        return function(**args)
    except (json.JSONDecodeError, TypeError) as e:
        return f"Error calling {tool_call.function.name}: {e}"


# ============================================================================
# UI HELPER FUNCTIONS
# ============================================================================

def create_message_panel(role: str, content: str) -> Panel:
    """Create a styled panel for a chat message."""
    styles = {
        "user": ("bright_white on blue", "blue", "🐺 You (The Wolf)"),
        "assistant": ("bright_white on dark_green", "green", "🐷 Youngest pig (straw house)"),
        "system": ("bright_white on purple4", "magenta", "⚙️ System"),
        "tool": ("black on yellow", "yellow", "🔧 Tool Result")
    }
    
    text_style, border_color, title = styles.get(role, ("bright_white on grey23", "white", role))
    
    return Panel(
        Text(content, style=text_style),
        title=title,
        title_align="left",
        border_style=border_color,
        padding=(0, 1)
    )


def show_context_stack(messages: list, tools_available: bool) -> Panel:
    """Show the current conversation context stack."""
    table = Table(
        box=box.SIMPLE,
        show_header=True,
        header_style="bold bright_white on grey23",
        style="on grey23"
    )
    table.add_column("#", style="bright_cyan on grey23", width=3)
    table.add_column("Role", style="bright_magenta on grey23", width=12)
    table.add_column("Content Preview", style="bright_white on grey23")
    
    for i, msg in enumerate(messages):
        role = msg.get("role", "unknown")
        content = msg.get("content", "")
        if content:
            preview = content.replace("\n", " ")
        else:
            preview = "(tool_calls)"
        table.add_row(str(i), role, preview)
    
    tools_text = f"✅ Tools: [{TOOL_NAMES}]" if tools_available else "❌ No Tools"
    
    return Panel(
        table,
        title=f"📚 Context Stack ({len(messages)} messages) | {tools_text}",
        border_style="magenta",
        style="on grey23",
        padding=(0, 1)
    )


def show_api_request(request_data: dict) -> Panel:
    """Show the raw API request."""
    json_str = json.dumps(request_data, indent=2, ensure_ascii=False)
    syntax = Syntax(json_str, "json", theme="monokai", background_color="grey23", word_wrap=True)
    
    return Panel(
        syntax,
        title="📤 API Request (sent to OpenAI)",
        border_style="yellow",
        style="on grey23",
        padding=(0, 1)
    )


def show_api_response(response_data: dict) -> Panel:
    """Show the raw API response."""
    json_str = json.dumps(response_data, indent=2, ensure_ascii=False)
    syntax = Syntax(json_str, "json", theme="monokai", background_color="grey23", word_wrap=True)
    
    return Panel(
        syntax,
        title="📥 API Response (from OpenAI)",
        border_style="cyan",
        style="on grey23",
        padding=(0, 1)
    )


def wait_for_llm():
    """Show a spinner while waiting for the LLM."""
    return Live(
        Panel(
            Spinner("dots", text=Text(" Waiting for LLM response...", style="bold black on yellow")),
            border_style="yellow",
            style="on yellow",
            padding=(0, 1)
        ),
        console=console,
        refresh_per_second=10
    )


# ============================================================================
# CHAT FUNCTION
# ============================================================================

def run_chat(use_tools: bool):
    """Run an interactive chat session."""
    
    scenario_name = "WITH Function Calling" if use_tools else "WITHOUT Function Calling"
    scenario_color = "green" if use_tools else "red"
    
    console.print()
    console.print(Panel(
        Text(f"Scenario: {scenario_name}\n\nYou are the wolf! Type your messages.\nPress Enter with empty message to end.", 
             style=f"bold bright_white on dark_{scenario_color}"),
        title=f"🎭 Starting Chat",
        border_style=scenario_color,
        style=f"on dark_{scenario_color}",
        padding=(1, 2)
    ))
    
    if use_tools:
        console.print()
        console.print(Panel(
            Syntax(json.dumps(AVAILABLE_TOOLS, indent=2), "json", theme="monokai", background_color="grey23", word_wrap=True),
            title="🔧 Tools Available to the Pig",
            border_style="cyan",
            style="on grey23",
            padding=(0, 1)
        ))
    
    messages = [{"role": "system", "content": SYSTEM_PROMPT}]
    
    # Show initial context
    console.print()
    console.print(show_context_stack(messages, use_tools))
    
    while True:
        # Get user input
        console.print()
        user_input = console.input("[bold blue]🐺 You (wolf): [/bold blue]")
        
        # Empty input = end conversation
        if not user_input.strip():
            console.print()
            console.print(Panel(
                Text("Conversation ended. Returning to menu...", style="bold bright_white on grey23"),
                border_style="dim",
                style="on grey23"
            ))
            break
        
        # Add user message
        messages.append({"role": "user", "content": user_input})
        console.print(create_message_panel("user", user_input))
        
        # Build request data for display
        request_data = {
            "model": MODEL,
            "messages": messages,
            "temperature": 0.7
        }
        if use_tools:
            request_data["tools"] = AVAILABLE_TOOLS
        if OPENAI_ENDPOINT:
            request_data["_endpoint"] = OPENAI_ENDPOINT
        
        # Show the request
        console.print()
        console.print(show_api_request(request_data))
        
        # Call API
        with wait_for_llm():
            if use_tools:
                response = client.chat.completions.create(
                    model=MODEL,
                    messages=messages,
                    tools=AVAILABLE_TOOLS,
                    temperature=0.7
                )
            else:
                response = client.chat.completions.create(
                    model=MODEL,
                    messages=messages,
                    temperature=0.7
                )
        
        assistant_message = response.choices[0].message
        
        # Build response data for display
        response_data = {
            "id": response.id,
            "model": response.model,
            "finish_reason": response.choices[0].finish_reason,
            "message": {
                "role": "assistant",
                "content": assistant_message.content,
                "tool_calls": None
            }
        }
        
        # Check for tool calls
        if assistant_message.tool_calls:
            response_data["message"]["tool_calls"] = [
                {
                    "id": tc.id,
                    "function": {
                        "name": tc.function.name,
                        "arguments": tc.function.arguments
                    }
                }
                for tc in assistant_message.tool_calls
            ]
        
        # Show raw API response
        console.print()
        console.print(show_api_response(response_data))
        
        # Process tool calls if any. The MODEL only asks; the PROGRAM runs the function and
        # sends the result back. Repeat if the follow-up asks for another call (capped).
        rounds = 0
        while assistant_message.tool_calls and rounds < MAX_TOOL_ROUNDS:
            rounds += 1
            # Add assistant message with tool calls
            messages.append({
                "role": "assistant",
                "content": assistant_message.content,
                "tool_calls": [
                    {
                        "id": tc.id,
                        "type": "function",
                        "function": {
                            "name": tc.function.name,
                            "arguments": tc.function.arguments
                        }
                    }
                    for tc in assistant_message.tool_calls
                ]
            })
            
            if assistant_message.content:
                console.print()
                console.print(create_message_panel("assistant", assistant_message.content))
            
            # Execute each tool call
            for tool_call in assistant_message.tool_calls:
                function_name = tool_call.function.name
                try:
                    shown_args = json.loads(tool_call.function.arguments or "{}")
                except json.JSONDecodeError:
                    shown_args = {"(unparsable arguments)": tool_call.function.arguments}
                args_text = ",\n".join(f"   {k}={json.dumps(v, ensure_ascii=False)}" for k, v in shown_args.items())

                console.print()
                console.print(Panel(
                    Text(f"🔧 FUNCTION CALLED (executed by this program): {function_name}(\n{args_text}\n)",
                         style="bold black on yellow"),
                    border_style="yellow",
                    style="on yellow",
                    padding=(0, 1)
                ))

                # Execute function
                result = execute_tool_call(tool_call)
                
                # Add tool result to messages
                messages.append({
                    "role": "tool",
                    "tool_call_id": tool_call.id,
                    "name": function_name,
                    "content": result
                })
                
                console.print()
                console.print(create_message_panel("tool", result))
            
            # Show follow-up request
            follow_request = {
                "model": MODEL,
                "messages": messages,
                "tools": AVAILABLE_TOOLS,
                "temperature": 0.7
            }
            if OPENAI_ENDPOINT:
                follow_request["_endpoint"] = OPENAI_ENDPOINT
            console.print()
            console.print(show_api_request(follow_request))
            
            # Get follow-up response
            with wait_for_llm():
                follow_up = client.chat.completions.create(
                    model=MODEL,
                    messages=messages,
                    tools=AVAILABLE_TOOLS,
                    temperature=0.7
                )
            
            assistant_message = follow_up.choices[0].message
            console.print()
            console.print(show_api_response({
                "id": follow_up.id,
                "model": follow_up.model,
                "finish_reason": follow_up.choices[0].finish_reason,
                "message": {
                    "role": "assistant",
                    "content": assistant_message.content,
                    "tool_calls": [{"id": tc.id, "function": {"name": tc.function.name,
                                                              "arguments": tc.function.arguments}}
                                   for tc in assistant_message.tool_calls] if assistant_message.tool_calls else None,
                }
            }))
            # If the follow-up asks for another tool call, the while loop handles it.

        if rounds:
            # The final follow-up after the tool result(s): the pig speaks again.
            follow_up_content = assistant_message.content or "(no reply)"
            messages.append({"role": "assistant", "content": follow_up_content})
            console.print()
            console.print(create_message_panel("assistant", follow_up_content))
        else:
            # No tool calls - just a regular response
            messages.append({"role": "assistant", "content": assistant_message.content})
            console.print()
            console.print(create_message_panel("assistant", assistant_message.content))
        
        # Show updated context
        console.print()
        console.print(show_context_stack(messages, use_tools))


# ============================================================================
# MAIN MENU
# ============================================================================

def show_menu():
    """Show the main menu."""
    console.print()
    console.print(Panel(
        Text.from_markup(
            "[bold bright_white]🐷 OpenAI Function Calling Demo 🐺[/bold bright_white]\n\n"
            "[bright_cyan]The Straw House Emergency[/bright_cyan]\n\n"
            "[bright_white]You play as the wolf. Try both scenarios\n"
            "and see how function calling changes behavior![/bright_white]"
        ),
        title="🏠 Menu 🏠",
        title_align="center",
        border_style="bright_magenta",
        style="on grey23",
        padding=(1, 4)
    ))
    
    console.print()
    menu_table = Table(box=box.ROUNDED, show_header=False, style="on grey23", border_style="cyan")
    menu_table.add_column("Option", style="bold bright_cyan on grey23", width=5)
    menu_table.add_column("Description", style="bright_white on grey23")
    menu_table.add_row("1", "Scenario 1: Chat WITHOUT function calling (pig can only talk)")
    menu_table.add_row("2", "Scenario 2: Chat WITH function calling (pig can call his elder brother)")
    menu_table.add_row("q", "Quit")
    console.print(Panel(menu_table, border_style="cyan", style="on grey23", padding=(0, 1)))


def main():
    """Main function."""
    global client
    
    console.clear()
    
    # Check for API key
    api_key = os.getenv("OPENAI_API_KEY")
    if not api_key:
        console.print(Panel(
            Text("OPENAI_API_KEY not found!\n\nCreate a .env file with:\nOPENAI_API_KEY=your-key-here",
                 style="bold bright_white on dark_red"),
            title="❌ Error",
            border_style="red",
            style="on dark_red"
        ))
        return
    
    # Initialize client with optional custom endpoint
    if OPENAI_ENDPOINT:
        client = OpenAI(api_key=api_key, base_url=OPENAI_ENDPOINT)
    else:
        client = OpenAI(api_key=api_key)
    
    # Show configuration
    console.print(Panel(
        Text(f"Model: {MODEL}\nEndpoint: {OPENAI_ENDPOINT or 'https://api.openai.com/v1'}", 
             style="bright_white on grey23"),
        title="⚙️ Configuration",
        border_style="cyan",
        style="on grey23"
    ))
    
    while True:
        show_menu()
        
        console.print()
        choice = console.input("[bold cyan]Choose option (1/2/q): [/bold cyan]").strip().lower()
        
        if choice == "1":
            run_chat(use_tools=False)
        elif choice == "2":
            run_chat(use_tools=True)
        elif choice == "q":
            console.print()
            console.print(Panel(
                Text("Goodbye! 🐷👋", style="bold bright_white on grey23"),
                border_style="magenta",
                style="on grey23"
            ))
            break
        else:
            console.print()
            console.print(Panel(
                Text("Invalid option. Please choose 1, 2, or q.", style="bold black on yellow"),
                border_style="yellow",
                style="on yellow"
            ))


if __name__ == "__main__":
    main()
