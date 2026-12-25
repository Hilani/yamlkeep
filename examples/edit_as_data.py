"""Sorts and extends a list as plain Python data, and writes only the difference back.

python edit_as_data.py values.yaml
"""

import sys

import yamlkeep

file = yamlkeep.load(sys.argv[1])

data = file.to_python()
data["ingress"]["hosts"] = sorted({*data["ingress"]["hosts"], "shop.example.org"})
data["env"].append({"name": "REGION", "value": "eu-north-1"})
data["resources"] = {"limits": {"cpu": 2}}

file.root = data  # what is the same stays as it is, with its comments
print(file.diff())
