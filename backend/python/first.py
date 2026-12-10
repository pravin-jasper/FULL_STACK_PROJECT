def longest(strs):
    prefix = strs[0]
    for word in strs:
        while not word.startswith(prefix):
            prefix = prefix[:-1]
    if prefix == "":
        print("There is no common prefix among the input strings.")
    else:
        print(prefix)
strs = ["dog", "racecar", "car"]
longest(strs)
