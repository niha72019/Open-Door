"""The blindfolded AI. It tries to request a blanket using only sound and keys.

Run:            python agent.py
Watch it work:  python agent.py --show
"""
import asyncio
import os
import sys

from dotenv import load_dotenv
from strands import Agent, ToolContext, tool
from strands.models import BedrockModel
from strands.models.gemini import GeminiModel
from strands.tools.executors import SequentialToolExecutor

from blindfold import BlindfoldedBrowser
from checks import find_problems, print_problems

MAX_STEPS = 40

INSTRUCTIONS = """You are testing a web page the way a blind person uses it.
You cannot see the page. You only know what your tools tell you was heard.
Tab moves to the next item, Shift+Tab goes back, Enter activates an item.
Use one tool at a time and listen to each result before choosing the next.
Type only when you are on a text box.
If an item has NO NAME you cannot know what it does. Remember it as a
problem, and press Enter on it to find out, as a real person might. You are
not stuck, and must not call finish, until you have tried every one.
If a message says something is missing, search for it with Tab. If you go all
the way round the page without finding it, you are stuck.
When the goal is done, or you are stuck, call finish. In your
explanation, mention only problems you actually met. Never invent one."""

SUMMARY_INSTRUCTIONS = """You tested a web page the way a blind person uses it. The test is over.
Tell a volunteer who is not technical what happened, in exactly two short sentences.
Sentence 1: what you managed to open or type on the page, without step numbers.
Sentence 2: the last "Message:" you heard, in quotes, and whether the request was sent.
The goal is only what you hoped to do, so never describe it as done.
Use only the steps listed. Do not guess at causes or mention anything that is not in them.
"NO NAME" means the item was there but had no name, so never say it was missing."""

GOAL = "Request 2 blankets. Name: Asha. Deliver to: Sector 12 bus stop."


def make_tools(browser, report):
    def out_of_steps(context):
        if len(browser.log) < MAX_STEPS:
            return False
        context.invocation_state.setdefault("request_state", {})["stop_event_loop"] = True
        return True

    @tool(context=True)
    async def press_key(key: str, tool_context: ToolContext) -> str:
        """Press one key and hear the result.

        Args:
            key: Tab, Shift+Tab, Enter, Space, ArrowDown or ArrowUp
        """
        if out_of_steps(tool_context):
            return "Out of steps."
        return await browser.press(key)

    @tool(context=True)
    async def type_text(text: str, tool_context: ToolContext) -> str:
        """Type into the text box you are on.

        Args:
            text: The words to type
        """
        if out_of_steps(tool_context):
            return "Out of steps."
        return await browser.type(text)

    @tool(context=True)
    def finish(outcome: str, explanation: str, tool_context: ToolContext) -> str:
        """End the test and report what happened.

        Args:
            outcome: "done" or "stuck"
            explanation: One or two plain sentences for a volunteer who is not technical
        """
        report.update(outcome=outcome, explanation=explanation)
        tool_context.invocation_state.setdefault("request_state", {})["stop_event_loop"] = True
        return "Test ended."

    return [press_key, type_text, finish]


async def summarize(model, steps, succeeded):
    """Tell the story of a test using only its recorded steps."""
    journey = "\n".join(f"{n}. {s['action']} -> heard: {s['heard']}" for n, s in enumerate(steps, 1))
    ending = "The request was sent." if succeeded else "The request was not sent."
    agent = Agent(model=model, system_prompt=SUMMARY_INSTRUCTIONS, callback_handler=None)
    try:
        result = await agent.invoke_async(f"Goal: {GOAL}\n\nSteps:\n{journey}\n\nResult: {ending}")
        return str(result).strip()
    except Exception as error:  # a failed summary should not lose the whole test
        print("No summary:", type(error).__name__)
        return f"The AI stopped after {len(steps)} steps. {ending}"


def print_step(action, heard):
    print(f"  {action:<18} -> {heard}")


async def run_test(page_path, show=False, model=None, on_step=print_step):
    """Test one page. Returns everything the results screen will need."""
    report = {"outcome": "stuck", "explanation": None}
    report["problems"] = await find_problems(page_path)
    if model is None:
        gemini_key = os.getenv("GEMINI_API_KEY")
        if gemini_key:
            model = GeminiModel(
                client_args={"api_key": gemini_key},
                model_id="gemini-3.5-flash-lite",
                params={"temperature": 0},
            )
        else:
            model = BedrockModel(
                model_id=os.getenv("MODEL_ID", "global.amazon.nova-2-lite-v1:0"),
                region_name=os.getenv("AWS_REGION", "us-east-1"),
                temperature=0,
            )
    async with BlindfoldedBrowser(page_path, show=show, on_step=on_step) as browser:
        agent = Agent(
            model=model,
            system_prompt=INSTRUCTIONS,
            tools=make_tools(browser, report),
            tool_executor=SequentialToolExecutor(),
            callback_handler=None,
        )
        await agent.invoke_async(f"Your goal: {GOAL} You are at the top of the page.")
        report["succeeded"] = await browser.succeeded()  # checked on the page, not by the AI
        report["steps"] = browser.log
    # The AI's own account of a failed test often contradicts its steps.
    if not report["succeeded"] or not report["explanation"]:
        report["explanation"] = await summarize(model, report["steps"], report["succeeded"])
    return report


async def main():
    sys.stdout.reconfigure(encoding="utf-8")  # the HTML contains emoji
    load_dotenv()
    print(f"Goal: {GOAL}\n")
    report = await run_test("pages/broken.html", show="--show" in sys.argv)
    print("\nRESULT:", "REQUEST SENT" if report["succeeded"] else "COULD NOT REQUEST A BLANKET")
    print(report["explanation"])
    print(f"\nPROBLEMS FOUND BY CODE: {len(report['problems'])}")
    print_problems(report["problems"])


if __name__ == "__main__":
    asyncio.run(main())
