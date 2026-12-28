// Only loaded for a Plan interview. Answers live in this view until Start Interview.
function mdviewInterview(starter, el, start) {
  const pages = [
    {
      title:ui("What tends to get in the way of your research?"),
      hint:ui("Think about habits across projects. Pick all that apply so the template can help each time."),
      line:items => ui("Recurring challenges · {0}", items),
      choices:[
        ui("I repeat the background in every chat"),
        ui("I forget why we made a decision"),
        ui("Details from different projects get mixed up"),
        ui("I struggle to reproduce earlier results"),
        ui("Assistants use different notation or assumptions"),
        ui("AI keeps making the same mistakes"),
        ui("I need an independent check on my work"),
        ui("I lose track of progress and next steps")
      ],
      examples:[
        ui("A short project brief can give each new chat the same background."),
        ui("A decision log can keep the reasons and alternatives next to each choice."),
        ui("Each project can have its own notes alongside a shared research guide."),
        ui("A run log can record the inputs, settings and checks behind each result."),
        ui("A shared glossary can keep notation, units and assumptions consistent."),
        ui("A checklist of past mistakes can give AI a chance to catch them next time."),
        ui("A second reviewer can work from the original question before seeing the first answer."),
        ui("A progress note can show where you stopped and what to do next.")
      ]
    },
    {
      title:ui("How do you usually do research?"),
      hint:ui("Choose the work you repeat. We’ll use it to suggest folders and notes for each new project."),
      line:items => ui("Recurring work · {0}", items),
      choices:[
        ui("Theory and mathematical derivations"),
        ui("Computation and simulation"),
        ui("Experiments and observations"),
        ui("Data analysis and visualization"),
        ui("Literature review"),
        ui("Papers and reports"),
        ui("Software development")
      ],
      groups:[
        ui("One main project"), ui("Several independent projects"),
        ui("Projects that share data or code"), ui("I haven’t decided yet")
      ]
    },
    {
      title:ui("How would you like AI to help?"),
      hint:ui("Pick as many roles as you like. Your template will tell each assistant what to read and record."),
      line:items => ui("Roles for AI · {0}", items),
      choices:[
        ui("Explore ideas and research questions"),
        ui("Help with calculations and analysis"),
        ui("Check results independently"),
        ui("Draft and revise papers with me"),
        ui("Record decisions, progress and next steps")
      ]
    }
  ];
  const answers = pages.map(() => ({chosen:new Set(), unsure:false, other:"", group:""}));
  const last = pages.length, root = el("section");
  root.id = "interview-setup";
  const prompt = el("textarea");
  prompt.id = "interview-prompt";
  prompt.setAttribute("aria-label", ui("Interview prompt"));
  prompt.spellcheck = false;
  prompt.oninput = updateDirty;

  function answered(a) {
    return a.unsure || a.chosen.size || a.other.trim() || a.group;
  }
  function updateDirty() {
    root.dataset.dirty = String(answers.some(answered) || prompt.value !== prompt.defaultValue);
  }
  function button(id, text, action, cls) {
    const node = el("button", cls, text);
    node.type = "button";
    node.id = id;
    node.onclick = action;
    return node;
  }
  function selectionText() {
    const lines = [];
    answers.forEach((a, index) => {
      const page = pages[index];
      const items = page.choices.filter(item => a.chosen.has(item));
      if (a.unsure) items.push(ui("I’m not sure. Please suggest a starting point."));
      if (a.other.trim()) items.push(a.other.trim());
      if (items.length) lines.push(page.line(items.join(" · ")));
      if (a.group) lines.push(ui("Project organization · {0}", a.group));
    });
    return lines.length ? lines.join("\n") + "\n\n" : "";
  }

  // Reuse the same editor when navigating back. Update the answer block without
  // erasing changes to the instructions. A manually rewritten block takes priority.
  let returnTo = 0;
  function review(content, actions) {
    const current = selectionText(), generated = current + starter;
    const draft = prompt.value, wasEdited = draft !== prompt.defaultValue;
    const previous = prompt.defaultValue.slice(0, -starter.length);
    const refresh = () => {
      prompt.defaultValue = generated;
      prompt.value = generated;
      prompt.scrollTop = 0;
      updateDirty();
    };
    if (!wasEdited) refresh();
    else if (previous !== current && draft.startsWith(previous)) {
      prompt.defaultValue = generated;
      prompt.value = current + draft.slice(previous.length);
      prompt.scrollTop = 0;
    }
    const submit = button("interview-start", ui("Start Interview"), start, "primary");
    prompt.readOnly = prompt.defaultValue !== generated;
    if (prompt.readOnly) {
      const notice = el("div", "interview-conflict");
      notice.append(el("span", "", ui("Your choices changed after you edited the summary. Which prompt should we use?")));
      const choose = reset => {
        if (reset) refresh();
        else {
          prompt.defaultValue = generated;
          prompt.value = draft;
          updateDirty();
        }
        notice.remove();
        prompt.readOnly = false;
        submit.disabled = false;
      };
      notice.append(button("interview-keep", ui("Keep my edits"), () => choose(false)),
        button("interview-reset", ui("Rebuild from choices"), () => choose(true)));
      submit.disabled = true;
      content.append(notice);
    }
    content.append(prompt);
    actions.append(button("interview-back", ui("Back"), () => show(returnTo)), submit);
  }

  function survey(index, content, actions) {
    const page = pages[index], a = answers[index];
    const grid = el("div", "interview-options"), tip = el("div","interview-tip");
    tip.setAttribute("role", "status");
    const checks = [];
    const unsure = el("input"), other = el("input");
    unsure.type = "checkbox";
    unsure.id = "interview-unsure";
    unsure.checked = a.unsure;
    const label = el("label","interview-unsure");
    label.append(unsure, ui("I’m not sure"));
    other.type = "text";
    other.id = "interview-other";
    other.maxLength = 400;
    other.placeholder = ui("Anything else? (optional)");
    other.setAttribute("aria-label", other.placeholder);
    other.value = a.other;
    const next = button("interview-next", "", () => show(index + 1), "primary");
    function update() {
      next.textContent = !answered(a) ? ui("Skip") : index === last - 1 ? ui("Review Prompt") : ui("Next");
      if (page.examples) {
        const recent = Array.from(a.chosen).at(-1);
        tip.textContent = recent ? page.examples[page.choices.indexOf(recent)] : "";
      }
      updateDirty();
    }
    function select() {
      a.unsure = unsure.checked = false;
      update();
    }
    for (const item of page.choices) {
      const choice = el("label"), check = el("input");
      check.type = "checkbox";
      check.checked = a.chosen.has(item);
      check.onchange = () => {
        if (check.checked) a.chosen.add(item);
        else a.chosen.delete(item);
        select();
      };
      checks.push(check);
      choice.append(check, item);
      grid.append(choice);
    }
    unsure.onchange = () => {
      a.unsure = unsure.checked;
      if (a.unsure) {
        checks.forEach(node => node.checked = false);
        a.chosen.clear();
      }
      update();
    };
    other.oninput = () => { a.other = other.value; select(); };
    const notes = el("div", "interview-notes");
    notes.append(label, other);
    content.append(grid, notes);
    if (page.examples) content.append(tip);
    if (page.groups) {
      const field = el("label", "interview-group", ui("How are your projects organized?"));
      const group = el("select");
      group.id = "interview-group";
      group.add(new Option(ui("Choose if you like"), ""));
      for (const value of page.groups) group.add(new Option(value, value));
      group.value = a.group;
      group.onchange = () => { a.group = group.value; update(); };
      field.append(group);
      content.append(field);
    }
    if (index) actions.append(button("interview-back", ui("Back"), () => show(index - 1)));
    if (index < last - 1) actions.append(button("interview-direct", ui("Go straight to AI design"), () => show(last), "link"));
    actions.append(next);
    update();
  }

  function show(index) {
    const final = index === last;
    if (final) returnTo = Number(root.dataset.step) - 1;
    root.dataset.step = String(index + 1);
    const progress = el("div", "interview-progress", ui("Step {0} of {1}", index + 1, last + 1));
    for (let i = 0; i <= last; i++) progress.append(el("span", i <= index ? "filled" : ""));
    const content = el("div", "interview-page");
    const actions = el("div", "interview-actions");
    const heading = el("h2", "", final ? ui("Review your interview prompt") : pages[index].title);
    heading.tabIndex = -1;
    const hint = final
      ? ui("Edit the text below. Start Interview sends it as the first message to the selected model in this window.")
      : pages[index].hint;
    content.append(progress, heading, el("p", "", hint));
    if (final) review(content, actions);
    else survey(index, content, actions);
    root.replaceChildren(content, actions);
    heading.focus({preventScroll:true});
  }
  show(0);
  return root;
}
