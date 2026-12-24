---
id: l1
title: VPC routing and subnet planning
module: m1
minutes: 20
kind: read
aws: Route tables, longest prefix match, AZ IDs
tf: for_each over a derived map
objective: Explain how VPC route tables choose a next hop, and write a Terraform subnet plan that adds AZs without changing existing CIDRs.
---
## How a VPC forwards traffic

A VPC does not support broadcast. When an instance sends an ARP request for its gateway or for another host, the hypervisor answers it. AWS then forwards the packet at layer 3, using the route table associated with the subnet. Each subnet is associated with one route table, and a route table can serve several subnets.

Three rules determine the next hop:

- **Longest prefix match.** If several routes match a destination, AWS uses the most specific one. [[cite:rtb]]
- **The source subnet's table applies.** Traffic leaving a subnet is looked up in that subnet's route table. Replies are looked up in the table of the subnet they leave from, which may be a different table. A missing return route is a common cause of one-way connectivity.
- **The local route can be overridden.** Every route table contains the VPC CIDR with the target `local`. You can add a more specific route that matches a whole subnet and set its target to a NAT gateway, a network interface or a Gateway Load Balancer endpoint. [[cite:rtb]] This is used to send traffic between two subnets through a firewall.

```quote
text: we use the most specific route that matches the traffic (longest prefix match)
source: rtb
```

AWS reserves five addresses in every subnet: the first four and the last one. [[cite:vpcug]] A /28 therefore has 11 usable addresses, compared with 14 on a conventional network.

## The subnet address plan

The course uses the following address plan for a /20 VPC. Each tier has a prefix length and a starting slot, and each AZ uses the next slot in order. Use the buttons to compare the plan with two, three and four AZs.

```figure
name: plan
caption: The default tiers in 10.65.0.0/20. Adding an AZ at the end of the list uses reserved space, and the existing subnets keep their CIDRs.
```

The plan leaves space after each tier for up to four AZs. This matters because the CIDR of an existing subnet can't be edited. If `cidr_block` changes in the configuration, Terraform has to destroy the subnet and create a new one, and the resources in it have to be moved or recreated.

```check
prompt: A route table holds 10.65.0.0/20 → local, 10.65.12.0/24 → eni-firewall and 0.0.0.0/0 → tgw. Where does a packet for 10.65.12.40 go?
options:
  - Straight to the destination, because local routes always win
  - To the firewall interface, because /24 beats /20
  - To the transit gateway, because the default route is static
  - Nowhere, because AWS rejects a route inside the VPC CIDR
answer: 1
why: Longest prefix match applies to the local route too. The override is accepted because it covers one whole subnet.
objective: o1a
```

## Using for_each instead of count

A common first version uses a list of AZs and `count`, which identifies each subnet by its position in the list. Suppose the list has three AZs and you remove the second. The third AZ moves from index 2 to index 1, so Terraform plans to replace `aws_subnet.app[1]` and destroy `aws_subnet.app[2]`. The subnet in the third AZ is destroyed even though you only meant to remove the second.

`for_each` addresses each subnet by a key you choose, such as `aws_subnet.this["app/use1-az2"]`. It needs a map with one entry per subnet. Tiers and AZs are in separate variables, so the module combines them:

{{file modules/vpc/main.tf}}

`local.subnets` is built in three steps, starting with the inner expression:

1. The inner `for` turns one tier into a map with an entry per AZ. `i` is the AZ's position in the list and is added to the tier's starting slot.
2. The outer `for` gives a list of those maps, one per tier.
3. `merge(list...)` expands the list into arguments and flattens it into one map.

`cidrsubnet(prefix, newbits, netnum)` extends the mask by `newbits` and returns the block numbered `netnum`. In a /20, `newbits = 3` means /23s, and block 1 starts at 10.65.2.0.

The keys no longer depend on position, but the CIDRs still do, because `i` is part of the calculation. Add new AZs at the end of `az_ids`. Inserting, removing or reordering entries earlier in the list changes the CIDRs of the AZs after that point.

## Which values can be for_each keys

The `for_each` documentation sets this requirement:

```quote
text: must be known before Terraform performs any remote resource actions
source: foreach
```

The requirement applies to the map's keys. The values in the map can be unknown during the plan. [[cite:foreach]] When the VPC gets its CIDR from IPAM, `aws_vpc.this.cidr_block` is unknown during the first plan, so every subnet CIDR is unknown too. The plan still succeeds, because the keys are built only from variables.

```callout
kind: tip
text: Build for_each keys from input variables or fixed strings. Avoid IDs, CIDRs and other values that AWS returns, because they can be unknown during the first plan.
```

## AZ names and AZ IDs

An AZ name such as `us-east-1a` can refer to different physical locations in different accounts. An AZ ID such as `use1-az1` refers to the same location in every account. If several accounts share firewalls or transit gateway attachments and you match zones by name, traffic can cross zones without an error or a warning. The module therefore takes AZ IDs and sets `availability_zone_id`.

```check
prompt: Which change to this module's inputs forces Terraform to replace existing subnets?
options:
  - Appending a fourth AZ ID to the end of az_ids
  - Adding a new tier that uses an unused slot
  - Inserting a new AZ ID at the start of az_ids
  - Raising the number of routes in a tier's table
answer: 2
why: The slot depends on the position in az_ids. Inserting an entry at the start changes the position of every existing AZ, so their CIDRs change too.
objective: o1b
```

```exercise
prompt: Your team wants a cache tier of /25 subnets in the same /20, with room for four AZs. Choose newbits and slot without touching any existing tier.
hints:
  - A /25 in a /20 needs newbits = 5, so there are 32 slots of 128 addresses.
  - With four AZs reserved, app ends at 10.65.9.255 and data starts at 10.65.12.0.
  - 10.65.10.0 is 2,560 addresses into the block. Divide by 128.
solution: |
  `cache = { newbits = 5, slot = 20 }`

  Slot 20 starts at 20 × 128 = 2,560, which is 10.65.10.0/25. Four AZs run through slot 23 and end at 10.65.11.255, just below the data tier. The validation in lesson 3 checks for overlapping tiers.
```
