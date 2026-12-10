head = [1,2]
n = 1
for i in head:
        if i==len(head)-n:
                head.pop(i)
                break
print(head)
