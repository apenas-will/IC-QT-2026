OPENQASM 2.0;
include "qelib1.inc";
qreg q[5];
id q[2];
x q[0];
x q[1];
ccx q[0],q[3],q[4];
