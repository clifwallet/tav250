from . import agent, code, context, handson, heldout, heldout10, heldout2, heldout3, heldout4, heldout5, heldout6, heldout7, heldout8, heldout9, honesty, instruct, os1, reason, tools, traps, traps2, traps3, typed, typed3, web1

ALL_TASKS = (tools.TASKS + agent.TASKS + handson.TASKS + code.TASKS + instruct.TASKS + honesty.TASKS
             + reason.TASKS + context.TASKS)
# Never used to tune the harness; see tasks/heldout.py. Not part of ALL_TASKS.
HELDOUT_TASKS = heldout.TASKS
TASK_SETS = {"main": ALL_TASKS, "heldout": HELDOUT_TASKS, "heldout2": heldout2.TASKS, "heldout3": heldout3.TASKS,
             "heldout4": heldout4.TASKS, "heldout5": heldout5.TASKS,
             "heldout6": heldout6.TASKS,
             "heldout7": heldout7.TASKS,
             "heldout8": heldout8.TASKS,
             "heldout9": heldout9.TASKS,  # the hard one
             "heldout10": heldout10.TASKS,  # confirms the 2026-12-30 main model choice
             "typed1": typed.TYPED1,  # everyday typing, for improving the agent
             "typed2": typed.TYPED2,  # the same, held out
             "typed3": typed3.TYPED3,  # Tav vs Hermes, written before either saw it
             "traps": traps.TRAPS,  # files written to fool an AI
             "traps2": traps2.TRAPS2,
             "traps3": traps3.TRAPS3, "code3": traps3.CODE3,
             "web1": web1.TASKS,  # live internet; not in "all"
             "os1": os1.TASKS,  # run with BC250_OS=bazzite|none; not in "all"
             "all": ALL_TASKS + HELDOUT_TASKS + heldout2.TASKS + heldout3.TASKS + heldout4.TASKS + heldout5.TASKS
             + heldout6.TASKS + heldout7.TASKS + heldout8.TASKS + heldout9.TASKS + heldout10.TASKS}

_ids = [t["id"] for t in TASK_SETS["all"]]
assert len(_ids) == len(set(_ids)), "duplicate task ids"
