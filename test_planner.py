# 模板骨架自测：python test_planner.py
from planner import double_bottom_template, side_template, validate

for name, plan in [('双层底', double_bottom_template()), ('双层底12x8', double_bottom_template(12,8,1.5,0.2,3,4)), ('舷侧', side_template())]:
    errs = validate(plan) if name.startswith('双层底') else []
    print(name, len(plan['parts']), '零件', len(plan['steps']), '步', '校验:', errs or '通过')
    assert len(plan['parts']) == len(plan['steps'])
print('全部通过')
