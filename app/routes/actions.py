import json
from flask import Blueprint, render_template
from app.services import actions_service

actions_bp = Blueprint('actions', __name__)


@actions_bp.route('/actions')
def actions_index():
    data = actions_service.generate_all_actions()
    summary = actions_service.get_action_summary(data)

    # Chart: impact by type
    impact_chart = json.dumps({
        'labels': [t.replace('_', ' ').title() for t in summary['by_type'].keys()],
        'values': [round(v['total_impact'], 0) for v in summary['by_type'].values()],
    })

    # Chart: priority distribution
    priority_chart = json.dumps({
        'labels': ['High', 'Medium', 'Low'],
        'values': [
            summary['priority_counts'].get('High', 0),
            summary['priority_counts'].get('Medium', 0),
            summary['priority_counts'].get('Low', 0),
        ],
        'colors': ['#d63031', '#fdcb6e', '#00b894'],
    })

    return render_template('actions.html',
        data=data,
        summary=summary,
        impact_chart=impact_chart,
        priority_chart=priority_chart,
    )
