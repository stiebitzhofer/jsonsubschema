'''
Created on June 24, 2019
@author: Andrew Habib
'''

import argparse
import json

from jsonsubschema._utils import load_json_file
from jsonsubschema.api import explainSubschema, isSubschema
from jsonsubschema.config import set_ignore_format


def main():
    ''' CLI entry point for jsonsubschema '''
    
    parser = argparse.ArgumentParser(description='CLI for ssonsubschema tool which checks whether a LHS JSON schema is a subschema (<:) of another RHS JSON schema.')
    parser.add_argument('LHS', metavar='lhs', type=str, help='Path to the JSON file which has the LHS JSON schema')
    parser.add_argument('RHS', metavar='rhs', type=str, help='Path to the JSON file which has the RHS JSON schema')
    parser.add_argument('--ignore-format', action='store_true', help='Treat format as an annotation that does not restrict strings')

    parser.add_argument('--explain', action='store_true', help='Print the reasons if LHS is not a subschema of RHS')

    args = parser.parse_args()
    set_ignore_format(args.ignore_format)
    s1_file_path = args.LHS
    s2_file_path = args.RHS

    s1 = load_json_file(s1_file_path, "LHS file:")
    s2 = load_json_file(s2_file_path, "RHS file:")

    if args.explain:
        reasons = explainSubschema(s1, s2)
        print("LHS <: RHS", not reasons)
        if reasons:
            print(json.dumps(reasons, indent=2, ensure_ascii=False))
    else:
        print("LHS <: RHS", isSubschema(s1, s2))

if __name__ == "__main__":

    main()
