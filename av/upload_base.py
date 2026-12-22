from av.state import save as save_state
def persist(st, save_callback):
    if st is not None:
        (save_callback or save_state)(st)
def mark_uncertain(job, key, st, save_callback):
    job[key] = True
    persist(st, save_callback)
def clear_uncertain(job, key, st, save_callback):
    job.pop(key, None)
    persist(st, save_callback)
def is_final_client_error(status):
    return status is not None and 400 <= status < 500 and status not in (408, 425, 429)
