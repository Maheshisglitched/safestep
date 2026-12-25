"use strict";
// New links keep the bearer token in a fragment, never in an API query.
const volunteerToken =
  new URLSearchParams(location.hash.slice(1)).get("token") ||
  new URLSearchParams(location.search).get("token");
let poll,
  sequence = 0,
  previous = "",
  updating = false;
const list = byId("tasksList");
function renderTasks(data) {
  byId("volHeaderName").textContent = data.volunteer.name;
  byId("volHeaderMeta").textContent =
    `${data.volunteer.location} · ${data.volunteer.skills.join(", ")} · Updates every 5 s`;
  list.innerHTML =
    data.tasks
      .map((task) => {
        const accepted = task.volunteer_response === "accepted";
        const details = [task.reporter_name, task.landmark, task.contact, task.notes]
          .filter(Boolean)
          .map(esc)
          .join(" · ");
        return `<article class="task" data-task="${task.id}">
      <div class="line"><b>Request #${task.id}</b><span class="pending">${accepted ? "Accepted" : "Awaiting your response"}</span></div>
      <div class="task-timeline" aria-label="Task progress">
        <span class="done">Assigned</span>
        <span class="${accepted ? "done" : "current"}">Accepted</span>
        <span class="${task.status === "resolved" ? "done" : accepted ? "current" : ""}">Resolved</span>
      </div>
      <h3>${esc(task.location_name)} · ${readable(task.need_type)}</h3>
      ${
        accepted
          ? `<p>${details || "No additional details provided."}</p>
         ${contactActions(task)}
         <button data-answer="resolve" class="btn-primary wide">Mark resolved</button>`
          : `<p class="meta">Details stay private until you accept. Unanswered tasks return to the coordinator.</p>
         <p>Respond by ${time(task.assignment_expires_at)}</p>
         <div class="btn-row">
           <button data-answer="accept" class="btn-success">Accept</button>
           <button data-answer="decline" class="btn-outline">Decline</button>
         </div>`
      }
      </article>`;
      })
      .join("") || '<div class="empty">No tasks assigned right now.</div>';
}
async function loadTasks() {
  const current = ++sequence;
  try {
    const data = await jsonRequest("/api/volunteer/tasks", {
      headers: { "X-Volunteer-Token": volunteerToken },
    });
    if (sequence !== current) return;
    byId("tasksError").textContent = "";
    const signature = JSON.stringify(data);
    if (previous !== signature) {
      renderTasks(data);
      previous = signature;
    }
  } catch (err) {
    if (sequence !== current) return;
    previous = "";
    list.replaceChildren();
    byId("volHeaderName").textContent = "Assigned tasks";
    byId("volHeaderMeta").textContent = "";
    byId("tasksError").textContent = err.message;
    if ([401, 403].includes(err.status)) clearInterval(poll);
  }
}
list.onclick = async (e) => {
  const button = e.target.closest("[data-answer]");
  if (!button || updating) return;
  const id = button.closest("[data-task]").dataset.task;
  const action = button.dataset.answer;
  if (action === "resolve" && !confirm("Close this practice task as resolved?")) return;
  updating = true;
  ++sequence;
  list.querySelectorAll("button").forEach((b) => (b.disabled = true));
  try {
    await jsonRequest(`/api/volunteer/tasks/${id}/respond`, {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-Volunteer-Token": volunteerToken },
      body: JSON.stringify({ action }),
    });
    byId("response").textContent = {
      accept: "Task accepted.",
      decline: "Task returned to coordinator.",
      resolve: "Task resolved.",
    }[action];
  } catch (err) {
    byId("response").textContent = err.message;
  } finally {
    previous = "";
    await loadTasks();
    updating = false;
  }
};

const form = byId("volRegForm");
const notice = byId("volRegStatus");
async function register() {
  const select = byId("volLocation");
  const submit = byId("volRegBtn");
  submit.disabled = true;
  try {
    const cities = await jsonRequest("/api/locations");
    groupCities(select, cities.locations);
    select.value = "mumbai";
    submit.disabled = false;
  } catch {
    notice.innerHTML = 'Cities unavailable. <a href="/volunteer">Try again</a>';
    return;
  }
  form.onsubmit = async (e) => {
    e.preventDefault();
    const skills = new FormData(form).getAll("skill");
    const name = byId("volName").value.trim();
    const phone = byId("volPhone").value.trim();
    if (!name || phone.length < 5 || !skills.length) {
      notice.textContent = "Enter a demo name, sample phone number and at least one skill.";
      return;
    }
    submit.disabled = true;
    notice.textContent = "Sending…";
    try {
      await jsonRequest("/api/volunteers/register", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          name,
          phone,
          location: select.value,
          skills,
          consent: byId("volConsent").checked,
        }),
      });
      form.reset();
      form.hidden = true;
      byId("another").hidden = false;
      notice.innerHTML =
        "<h3>Registration received</h3><p>Awaiting coordinator review. Once verified, open the private link from the coordinator to see your tasks.</p>";
    } catch (err) {
      notice.textContent = err.message;
    } finally {
      submit.disabled = false;
    }
  };
  byId("another").onclick = () => {
    form.hidden = false;
    byId("another").hidden = true;
    select.value = "mumbai";
    notice.textContent = "";
    byId("volName").focus();
  };
}
byId("openAssignment").onsubmit = (e) => {
  e.preventDefault();
  const field = byId("privateLink");
  try {
    const url = new URL(field.value.trim(), location.origin);
    const token = new URLSearchParams(url.hash.slice(1)).get("token") || url.searchParams.get("token");
    if (url.origin !== location.origin || url.pathname !== "/volunteer" || !token) throw Error();
    field.value = "";
    history.replaceState(null, "", "/volunteer#token=" + encodeURIComponent(token));
    location.reload();
  } catch {
    byId("privateError").textContent = "Use the complete private link from this SafeStep server.";
  }
};
if (volunteerToken) {
  history.replaceState(null, "", "/volunteer");
  byId("posterTitle").textContent = "Your task desk";
  byId("posterCopy").textContent =
    "Keep your private link safe. Use it again to reopen your workspace after a reload.";
  byId("registerCard").hidden = true;
  byId("tasksCard").hidden = false;
  byId("refreshTasksBtn").onclick = loadTasks;
  window.addEventListener("pageshow", (event) => {
    if (event.persisted) location.reload();
  });
  poll = setInterval(() => {
    if (!updating && !document.hidden) loadTasks();
  }, 5000);
  document.addEventListener("visibilitychange", () => {
    if (!document.hidden && !updating) loadTasks();
  });
  loadTasks();
} else register();
