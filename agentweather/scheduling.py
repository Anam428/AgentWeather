def retrain_if_requested(result,frame,store,trainer):
    if not result.get('retrain'):return False
    store.log('activity',agent='training',decision='training_started',trigger='drift')
    trainer(frame,store)
    store.log('activity',agent='training',decision='training_completed',trigger='drift')
    return True
