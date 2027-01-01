def retrain_if_requested(result,frame,store,trainer):
    if not result.get('retrain'):return False
    trigger='controlled_drift_verification' if result.get('controlled_test') else 'drift'
    store.log('activity',agent='training',decision='training_started',trigger=trigger)
    trainer(frame,store)
    store.log('activity',agent='training',decision='training_completed',trigger=trigger)
    return True
