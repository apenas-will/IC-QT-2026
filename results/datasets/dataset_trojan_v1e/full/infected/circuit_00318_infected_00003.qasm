OPENQASM 2.0;
include "qelib1.inc";
qreg q[5];
u(pi,pi/2,pi/2) q[3];
cx q[4],q[0];
ccx q[2],q[1],q[0];
x q[4];
cx q[0],q[4];
